# FINAL — IEEE 802.11e EDCA throughput vs. number of stations, with load-adaptive EDCA parameters

> [!NOTE]
> **Lubin OUISSE**  
> E11502007  

## 1. Problem and Motivation

In infrastructure Wireless LANs (WLANs) using IEEE 802.11e Enhanced Distributed Channel Access (EDCA), Quality of Service (QoS) differentiation relies on assigning smaller Arbitration Interframe Space Numbers (`AIFSN`) and smaller Contention Windows (`CWmin`, `CWmax`) to higher-priority Access Categories (`AC_VO` and `AC_VI`) than to best-effort (`AC_BE`) and background (`AC_BK`) traffic.

**Core Problem:** Under multi-station uplink contention (`N` → 16 stations), the static default EDCA parameter set (Table 1 of Mangold et al., 2003) causes severe throughput degradation as station density increases:
* `AC_VO` uses a very small contention window (`CWmin = 3`, `CWmax = 7`), giving stations only 4 to 8 backoff slots.
* When `N` stations simultaneously contend on the uplink, multiple `AC_VO` backoff entities select the same slot and collide repeatedly.
* Beyond `N = 6`, `AC_VO` and `AC_VI` diverge sharply from the offered load line (`16.0 Mb/s` at `N = 16`), while `AC_BE` and `AC_BK` suffer near-total starvation (`0.0 Mb/s`).

**Motivation:** Mangold et al. explicitly observe that static Table 1 parameters are unsuitable for dense hotspots and recommend that the Hybrid Coordinator dynamically adapt the EDCA parameter set to current network and traffic load. This project implements and evaluates a station-count-adaptive EDCA parameter policy in `ns-3.48` across **100 independent random-seed replications** per operating point.

## 2. Network Topology & Scenario Models

We evaluate two complementary scenarios in an isolated 5 GHz IEEE 802.11a QoS Basic Service Set (QBSS) with no hidden nodes (all stations placed on a 5 m radius circle around the AP at `(0, 0, 0)` m):

1. **Scenario A — Multi-Station Uplink Contention (Figure 9 Baseline & Modification Target):**
   * 1 AP (HC) and `N` ∈ `{1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16}` contending stations.
   * Each station generates 4 uplink UDP flows (1 per AC: `AC_VO`, `AC_VI`, `AC_BE`, `AC_BK`), each offering `1.0 Mb/s` (`4 × 1 Mb/s = 4 Mb/s` per station; `N Mb/s` offered per AC across the BSS).
2. **Scenario B — Single-Transmitter Downlink Priority Sanity Check (Figure 8):**
   * 1 AP (HC) transmitting 12 downlink UDP flows (3 flows per AC, 1 per AC to each of 3 receiving stations).
   * Total offered load per AC sweeps across `{0, 1.5, 3, 4.5, 6, 7.5, 9, 12, 15, 18, 24, 30}` Mb/s to verify that strict priority differentiation (`AC_VO` > `AC_VI` > `AC_BE` > `AC_BK`) is preserved.

## 3. `ns-3` Setup & Statistical Methodology

To eliminate single-seed variance and satisfy statistical rigor, every operating point is evaluated across **100 independent replications** initialized with unique cryptographic random seeds (`RngSeed`) and run indices (`RngRun = 1..100`).

| Parameter | Figure 9 Setup (`fig9-edca-throughput.cc`) | Figure 8 Setup (`fig8-edca-throughput.cc`) |
| :--- | :--- | :--- |
| **Simulator & Orchestration** | `ns-3.48` + `plot_fig9.py` (`ProcessPoolExecutor`) | `ns-3.48` + `plot_fig8.py` (`ProcessPoolExecutor`) |
| **Topology** | 1 AP + `N` ∈ `{1..16}` STAs (5 m circle) | 1 AP + 3 STAs (5 m radius) |
| **PHY / Rate Control** | 802.11a, Data 24 Mb/s, Ctrl 6 Mb/s, no RTS/CTS | 802.11a, Data 24 Mb/s, Ctrl 6 Mb/s, no RTS/CTS |
| **Traffic Direction & Load** | `4N` uplink flows, 1.0 Mb/s per stream (4 Mb/s per STA) | 12 downlink flows, 0–30 Mb/s per AC |
| **Packet Size & Arrivals** | 512-byte MSDU, Poisson (`ExponentialRandomVariable`) | 512-byte MSDU, Poisson (`ExponentialRandomVariable`) |
| **Duration & Warmup** | 10.0 s total (1.0 s warmup, 9.0 s measured) | 10.0 s total (1.0 s warmup, 9.0 s measured) |
| **Replications & Seeds** | **100 random seeds** per `N` (1,400 runs/policy) | **100 random seeds** per rate (1,200 runs/policy) |
| **Reported Metrics** | Mean per-AC throughput ± 95% CI, aggregate throughput, CSV logs (`*_raw_runs.csv`, `*_summary.csv`) | Mean per-AC throughput ± 95% CI, aggregate throughput, CSV logs (`*_raw_runs.csv`, `*_summary.csv`) |

## 4. A4 Baseline Reproduction (100-Seed Reference)

### 4.1 Figure 9 Baseline — Multi-Station Uplink Contention (Table 1 EDCA)

#### Graph: Figure 9 Baseline
<img width="800" height="560" alt="Figure_9_baseline_1" src="https://github.com/user-attachments/assets/1ea192ef-816c-4919-bd73-af6d6672170f" />

#### Graph: Original Paper Figure 9 Reference
<img width="557" height="633" alt="image" src="https://github.com/user-attachments/assets/34503505-761d-4745-915f-1a3bb008c71c" />
 
**Baseline Observations & Why Degradation Is Less Dramatic Than in the Original Paper:**

- **Low Contention (N <= 3):** When only a few stations are active, the wireless channel has plenty of capacity, so all four traffic classes easily transmit everything they generate.
- **Onset of Congestion (N = 4..6):** As more stations join and compete for airtime, lower-priority traffic (AC_BK and AC_BE) is quickly starved out so higher-priority voice and video can keep transmitting.
- **High Contention (N > 6) vs. the Original Paper:** Once many stations are transmitting at once, even voice (AC_VO) and video (AC_VI) lose throughput because their small contention windows cause frequent collisions. However, this drop is **less severe** in ns-3.48 than in Mangold et al. for three main reasons:
  1. **Higher Offered Load in the Paper's Plot:** The dashed offer curve in Mangold et al.'s Figure 9 climbs more steeply than a simple linear per-station increase, pushing their network into heavy congestion much earlier.
  2. **Ratified Standard vs. Early Draft Simulator:** ns-3.48 models the finalized IEEE 802.11 EDCA rules, whereas the original paper used a custom simulator based on an early draft (802.11e/D5.0) and a custom radio error model.
  3. **Buffer and Packet-Drop Behavior:** Differences in how queues and expired packets are handled allow the ns-3.48 network to maintain a steady baseline of voice and video traffic rather than collapsing almost completely.

### 4.2 Figure 8 Baseline — Priority Differentiation Sanity Check 

#### Graph: Figure 8 Baseline 
<img width="800" height="560" alt="Figure_8_baseline_1" src="https://github.com/user-attachments/assets/fdc56fb1-5b2e-43a3-8c6b-47c852b26464" />

#### Graph: Original Paper Figure 8 Reference
<img width="537" height="586" alt="image" src="https://github.com/user-attachments/assets/82fcf2fc-4d4e-427d-9e4a-43a8e5040c76" />

**Baseline Observations:**
* Below `3.0 Mb/s` per AC, all four categories carry 100% of offered traffic.
* As total offered load exceeds channel capacity (`~14.3 Mb/s`), lower-priority queues are starved in strict priority order: `AC_BK` drops to `~0.8 Mb/s` at `4.5 Mb/s` and `0.0 Mb/s` by `9.0 Mb/s`; `AC_BE` peaks at `~3.2 Mb/s` (`3.0–4.5 Mb/s` offer) and drops to `~0.1 Mb/s` at saturation; `AC_VI` peaks at `~6.3 Mb/s` (`6.0 Mb/s` offer) before settling at `~2.8 Mb/s`; and `AC_VO` plateaus at `~11.4 Mb/s` for offered rates `>= 12.0 Mb/s`.

## 5. Proposed Modification: Load-Adaptive EDCA Contention Window Policy

### Design Rationale

To mitigate multi-station collision collapse without sacrificing low-load latency or priority ordering, the Hybrid Coordinator (AP) dynamically scales `CWmin` and `CWmax` with the number of active contending stations `N_cont` and snaps values to standard binary exponential backoff boundaries (`2^k - 1 <= 1023`):

```
NextPow2Minus1(x) = min(1023, 2^ceil(log2(x + 1)) - 1)
```

For `N_cont > 1`:
* **`AC_VO` (`AIFSN = 2`):** `CWmin = NextPow2Minus1(2 * N_cont - 1)`, `CWmax = NextPow2Minus1(4 * N_cont - 1)`
* **`AC_VI` (`AIFSN = 2`):** `CWmin = NextPow2Minus1(4 * N_cont - 1)`, `CWmax = NextPow2Minus1(8 * N_cont - 1)`
* **`AC_BE` (`AIFSN = 3`):** `CWmin = NextPow2Minus1(8 * N_cont - 1)`, `CWmax = 1023`
* **`AC_BK` (`AIFSN = 7`):** `CWmin = NextPow2Minus1(8 * N_cont - 1)`, `CWmax = 1023`

### Parameter Progression Across Network Load

| Contending Nodes (`N_cont`) | `AC_VO` (`AIFSN`/`CWmin`/`CWmax`) | `AC_VI` (`AIFSN`/`CWmin`/`CWmax`) | `AC_BE` (`AIFSN`/`CWmin`/`CWmax`) | `AC_BK` (`AIFSN`/`CWmin`/`CWmax`) |
| :--- | :--- | :--- | :--- | :--- |
| `N_cont = 1` (Fig. 8 AP / Single STA) | `2 / 3 / 7` (Table 1) | `2 / 7 / 15` (Table 1) | `3 / 15 / 1023` (Table 1) | `7 / 15 / 1023` (Table 1) |
| `N_cont = 4` (Light Contention) | `2 / 7 / 15` | `2 / 15 / 31` | `3 / 31 / 1023` | `7 / 31 / 1023` |
| `N_cont = 8` (Moderate Contention) | `2 / 15 / 31` | `2 / 31 / 63` | `3 / 63 / 1023` | `7 / 63 / 1023` |
| `N_cont = 16` (Heavy Contention) | `2 / 31 / 63` | `2 / 63 / 127` | `3 / 127 / 1023` | `7 / 127 / 1023` |

**Key Properties:**
1. **Strict Priority Preservation:** At every `N_cont`, `AIFSN` and `CW` strictly satisfy `AC_VO < AC_VI < AC_BE < AC_BK`.
2. **Zero Overhead at Low Load:** When `N_cont = 1` (e.g., single-AP downlink in Figure 8 or 1 active uplink station), parameters revert identically to Table 1 defaults.

## 6. Results: Baseline vs. Load-Adaptive EDCA

### 6.1 Figure 9 — Multi-Station Throughput Comparison (`N = 1..16`)

#### Graph: Modified EDCA All-AC Overview
<img width="800" height="560" alt="Figure_9_mod_1" src="https://github.com/user-attachments/assets/d5577359-b486-4bf6-9992-8ca60aebc730" />

#### Graph: Direct Overlay — Voice (`AC_VO`) Baseline vs. Adaptive CW 
<img width="800" height="560" alt="fig9_voice_comparison" src="https://github.com/user-attachments/assets/cc4658d8-ab2a-4cd8-80fb-335312d25590" />

#### Graph: Direct Overlay — Video (`AC_VI`) Baseline vs. Adaptive CW 
<img width="800" height="560" alt="fig9_video_comparison" src="https://github.com/user-attachments/assets/2a719913-7799-4947-9ed7-3fbeabf87bad" />

#### Summary Comparison Table (Values from 100-Run Plots & Summary CSVs)

| Operating Point | Metric | Baseline (Table 1) | Adaptive CW Policy | Change (Delta / %) |
| :--- | :--- | :--- | :--- | :--- |
| **`N = 5` Stations** | `AC_VI` Mean Throughput | `~4.1 Mb/s` | **`~5.2 Mb/s`** | **`+1.1 Mb/s` (`+27%`)** — matches offered load |
| **`N = 8` Stations** | `AC_VO` Mean Throughput | `~5.1 Mb/s` | **`~6.8 Mb/s`** | **`+1.7 Mb/s` (`+33%`)** |
| **`N = 8` Stations** | `AC_VI` Mean Throughput | `~1.9 Mb/s` | **`~3.1 Mb/s`** | **`+1.2 Mb/s` (`+63%`)** |
| **`N = 8` Stations** | `AC_BE` Mean Throughput | `~0.05 Mb/s` | **`~0.3 Mb/s`** | **`+0.25 Mb/s`** |
| **`N = 8` Stations** | Aggregate Throughput (All ACs) | `~7.1 Mb/s` | **`~10.2 Mb/s`** | **`+3.1 Mb/s` (`+44%`)** |
| **`N = 16` Stations** | `AC_VO` Mean Throughput | `~3.5 Mb/s` | **`~6.4 Mb/s`** | **`+2.9 Mb/s` (`+83%`)** |
| **`N = 16` Stations** | `AC_VI` Mean Throughput | `~1.4 Mb/s` | **`~3.1 Mb/s`** | **`+1.7 Mb/s` (`+121%`)** |
| **`N = 16` Stations** | `AC_BE` Mean Throughput | `~0.0 Mb/s` | **`~0.4 Mb/s`** | **`+0.4 Mb/s`** |
| **`N = 16` Stations** | Aggregate Throughput (All ACs) | `~4.9 Mb/s` | **`~9.9 Mb/s`** | **`+5.0 Mb/s` (`+102%`)** |

**Analysis of Figure 9 Impact:**
* **Extended Offered-Load Tracking (`N = 1..7`):** Under `Adaptive CW`, `AC_VO` tracks the `1.0 Mb/s × N` offered load line all the way up to `N = 7` (`~7.0 Mb/s`, peaking at `~7.1 Mb/s` at `N = 9`), whereas the baseline began saturating at `N = 6` (`~5.7 Mb/s`). Similarly, `AC_VI` tracks the `5.0 Mb/s` offered line at `N = 5` (`~5.2 Mb/s` vs. `~4.1 Mb/s` in the baseline).
* **Substantial High-Contention Recovery (`N = 8..16`):** At `N = 16`, widening `AC_VO`'s contention window from `3/7` to `31/63` nearly doubles `AC_VO` throughput from `~3.5 Mb/s` to **`~6.4 Mb/s` (`+83%`)**, while `AC_VI` more than doubles from `~1.4 Mb/s` to **`~3.1 Mb/s` (`+121%`)** and `AC_BE` retains a non-zero share (`~0.4 Mb/s` vs. `0.0 Mb/s`).
* **Doubled Aggregate BSS Capacity:** Total aggregate throughput across all four ACs at `N = 16` increases from `~4.9 Mb/s` to **`~9.9 Mb/s` (`+102%`)**, reclaiming half of the airtime previously lost to repeated collisions while preserving strict priority ordering (`AC_VO > AC_VI > AC_BE > AC_BK`).

### 6.2 Figure 8 — Priority Differentiation Verification

#### Graph: Direct Overlay — Figure 8 `AC_VO` Baseline vs. Adaptive CW (`fig8_compare_vo.png`)
<img width="2400" height="1680" alt="fig8_compare_vo" src="https://github.com/user-attachments/assets/5188df9e-ca39-4431-ac59-553957d56a53" />

#### Graph: Direct Overlay — Figure 8 `AC_VI` Baseline vs. Adaptive CW (`fig8_compare_vi.png`)
<img width="2400" height="1680" alt="fig8_compare_vi" src="https://github.com/user-attachments/assets/fee62355-e087-4d31-88ac-3f8f4f04db8c" />

#### Graph: Modified EDCA All-AC Overview (`Figure_8_modified_1.png`)
<img width="800" height="560" alt="Figure_8_modified_1" src="https://github.com/user-attachments/assets/7e7c632b-741b-433c-bb3c-699ae514019b" />

**Analysis of Figure 8 Impact:**
* As seen in `fig8_compare_vo.png`, `fig8_compare_vi.png`, and `Figure_8_modified_1.png`, the `Baseline (Table 1)` and `Adaptive CW` curves overlap across the entire `0–30 Mb/s` offered-load sweep.
* Because Figure 8 evaluates single-transmitter downlink contention from the AP (`N_cont = 1`), the adaptive policy selects `2/3/7`, `2/7/15`, `3/15/1023`, and `7/15/1023`.
* Saturation throughput remains unchanged (`AC_VO ≈ 11.4 Mb/s`, `AC_VI ≈ 2.8 Mb/s`, `AC_BE ≈ 0.1 Mb/s`, `AC_BK = 0.0 Mb/s`, aggregate `≈ 14.3 Mb/s`), confirming that strict QoS priority differentiation is preserved with zero regression when contention is absent.

## 7. Limitations & Conclusion

### Conclusion

This study reproduced Figures 8 and 9 of Mangold et al. (2003) in `ns-3.48` using **100 random-seed replications** per operating point and evaluated a load-adaptive EDCA contention window policy. While the baseline multi-station degradation in `ns-3.48` is milder than in the original paper's pre-standard simulator, static Table 1 parameters still lose over half of available channel capacity to collisions by `N = 16`. Scaling `CWmin` and `CWmax` with station count `N` increases aggregate throughput at `N = 16` by **+102%** (`~4.9 Mb/s` → `~9.9 Mb/s`), boosts `AC_VO` by **+83%** (`~3.5 Mb/s` → `~6.4 Mb/s`), and leaves single-transmitter QoS differentiation on Figure 8 completely intact.

### Key Limitations

1. **Fundamental Uncertainty in Active Station Demand (Knowing *When* to Adapt):**
   * The primary practical limitation of this analysis is that our simulation passes the exact number of actively transmitting stations `N` directly into `ApplyEdcaPolicy`. In a real IEEE 802.11e deployment, the base station (AP / HC) knows how many stations are *associated*, but **cannot directly know how many associated stations are simultaneously backlogged and demanding throughput** at any given instant.
   * Consequently, the hardest real-world problem is not computing `CWmin` once `N` is known, but **deciding *when* to trigger an EDCA parameter update**:
     * If the AP scales `CWmin` based on *associated* stations when most stations are idle, active flows suffer unnecessary backoff idle time and higher latency.
     * Conversely, reacting too slowly to sudden traffic bursts leaves the BSS exposed to collision collapse, while updating Beacon EDCA Parameter Set elements too frequently introduces signaling overhead and transient synchronization mismatches across stations.
   * Practical controllers must therefore infer active contention indirectly (e.g., via moving averages of channel busy ratio, failed ACK / retry rates, or collision probability estimators) and apply hysteresis thresholds before broadcasting new EDCA parameters.
2. **Idealized Channel & No Hidden Nodes:** All stations are placed within 5 m of the AP at a fixed `24 Mb/s` PHY rate (`ConstantRateWifiManager`) without fading, rate adaptation, or hidden terminals.
