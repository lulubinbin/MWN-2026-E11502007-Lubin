/*
 * Reproduces the scenario of Figure 9 from Mangold et al.,
 * "Analysis of IEEE 802.11e for QoS Support in Wireless LANs" (IEEE Wireless Commun., 2003).
 *
 * Topology: N contending STAs (1..16) -> 1 AP (HC), where each STA
 * transmits 4 uplink streams (AC_VO, AC_VI, AC_BE, AC_BK) at 1000 kb/s (1 Mb/s) each
 * (4 Mb/s total offered traffic per STA; 4*N streams total) with Poisson MSDU arrivals.
 */

#include "ns3/applications-module.h"
#include "ns3/core-module.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/internet-module.h"
#include "ns3/mobility-module.h"
#include "ns3/network-module.h"
#include "ns3/wifi-module.h"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <map>
#include <string>
#include <vector>

using namespace ns3;

NS_LOG_COMPONENT_DEFINE("Fig9EdcaThroughput");

namespace
{
class PoissonUdpSender : public Application
{
  public:
    PoissonUdpSender() = default;
    ~PoissonUdpSender() override = default;

    void Setup(Address peer,
               uint32_t packetSize,
               double meanInterArrivalSec,
               uint8_t tos,
               Ptr<ExponentialRandomVariable> rng)
    {
        m_peer = peer;
        m_packetSize = packetSize;
        m_tos = tos;
        m_rng = rng;
        if (m_rng)
        {
            m_rng->SetAttribute("Mean", DoubleValue(meanInterArrivalSec));
        }
    }

  private:
    void StartApplication() override
    {
        if (!m_socket)
        {
            m_socket = Socket::CreateSocket(GetNode(), UdpSocketFactory::GetTypeId());
            m_socket->SetIpTos(m_tos);
            m_socket->Connect(m_peer);
        }
        m_running = true;
        ScheduleNext();
    }

    void StopApplication() override
    {
        m_running = false;
        if (m_sendEvent.IsPending())
        {
            Simulator::Cancel(m_sendEvent);
        }
        if (m_socket)
        {
            m_socket->Close();
        }
    }

    void ScheduleNext()
    {
        if (!m_running || !m_rng)
        {
            return;
        }
        double interval = m_rng->GetValue();
        if (interval < 0.0)
        {
            interval = 0.0;
        }
        m_sendEvent = Simulator::Schedule(Seconds(interval), &PoissonUdpSender::SendPacket, this);
    }

    void SendPacket()
    {
        if (!m_running || !m_socket)
        {
            return;
        }
        Ptr<Packet> pkt = Create<Packet>(m_packetSize);
        m_socket->Send(pkt);
        ScheduleNext();
    }

    Ptr<Socket> m_socket;
    Address m_peer;
    uint32_t m_packetSize{512};
    uint8_t m_tos{0};
    Ptr<ExponentialRandomVariable> m_rng;
    EventId m_sendEvent;
    bool m_running{false};
};

void
ConfigureAc(Ptr<QosTxop> txop, uint8_t aifsn, uint32_t cwMin, uint32_t cwMax, Time txopLimit)
{
    NS_ABORT_MSG_IF(!txop, "Null QosTxop pointer");
    txop->SetAifsn(aifsn);
    txop->SetMinCw(cwMin);
    txop->SetMaxCw(cwMax);
    txop->SetTxopLimit(txopLimit);
}

uint32_t
NextPowerOfTwoMinusOne(uint32_t target)
{
    uint32_t cw = 3;
    while (cw < target && cw < 1023)
    {
        cw = (cw << 1) | 1;
    }
    return std::min<uint32_t>(cw, 1023);
}

void
ApplyEdcaPolicy(NetDeviceContainer& allDevices, uint32_t nContenders, bool adaptive)
{
    uint32_t voMin = 3, voMax = 7;
    uint32_t viMin = 7, viMax = 15;
    uint32_t beMin = 15, beMax = 1023;
    uint32_t bkMin = 15, bkMax = 1023;

    if (adaptive && nContenders > 1)
    {
        voMin = NextPowerOfTwoMinusOne(2 * nContenders - 1);
        voMax = NextPowerOfTwoMinusOne(4 * nContenders - 1);

        viMin = NextPowerOfTwoMinusOne(4 * nContenders - 1);
        viMax = NextPowerOfTwoMinusOne(8 * nContenders - 1);

        beMin = NextPowerOfTwoMinusOne(8 * nContenders - 1);
        bkMin = NextPowerOfTwoMinusOne(8 * nContenders - 1);
    }

    for (uint32_t i = 0; i < allDevices.GetN(); ++i)
    {
        Ptr<WifiNetDevice> wifiDev = DynamicCast<WifiNetDevice>(allDevices.Get(i));
        Ptr<WifiMac> mac = wifiDev->GetMac();
        NS_ABORT_MSG_IF(!mac, "Null WifiMac pointer");

        ConfigureAc(mac->GetQosTxop(AC_VO), 2, voMin, voMax, MicroSeconds(0));
        ConfigureAc(mac->GetQosTxop(AC_VI), 2, viMin, viMax, MicroSeconds(0));
        ConfigureAc(mac->GetQosTxop(AC_BE), 3, beMin, beMax, MicroSeconds(0));
        ConfigureAc(mac->GetQosTxop(AC_BK), 7, bkMin, bkMax, MicroSeconds(0));
    }
}
} // namespace

int
main(int argc, char* argv[])
{
    uint32_t nStas = 4;               // Number of contending stations (1..16)
    double perStreamKbps = 1000.0;    // 1000 kb/s (1 Mb/s) per AC per STA (4 Mb/s per STA total)
    uint32_t packetSize = 512;        // 512-byte MSDUs per paper evaluation
    double simTime = 10.0;            // Simulation duration in seconds
    double warmupTime = 1.0;          // Warmup before measuring throughput
    uint32_t seed = 1;                // RNG base seed (RngSeedManager::SetSeed)
    uint32_t run = 1;                 // RNG run index (RngSeedManager::SetRun)
    bool disableBeacons = false;      // Keep beacons enabled so STAs discover and associate with AP
    bool useAdaptiveEdca = false;     // Toggle adaptive CW scaling based on nStas

    CommandLine cmd(__FILE__);
    cmd.AddValue("nStas", "Number of contending transmitting stations (1..16)", nStas);
    cmd.AddValue("perStreamKbps", "Offered traffic per AC stream per station in kb/s", perStreamKbps);
    cmd.AddValue("packetSize", "MSDU payload size in bytes", packetSize);
    cmd.AddValue("simTime", "Total simulation time in seconds", simTime);
    cmd.AddValue("warmupTime", "Warmup time in seconds before stats reset", warmupTime);
    cmd.AddValue("seed", "RNG seed (RngSeedManager::SetSeed)", seed);
    cmd.AddValue("run", "RNG run index (RngSeedManager::SetRun)", run);
    cmd.AddValue("disableBeacons", "Disable AP beacon generation", disableBeacons);
    cmd.AddValue("useAdaptiveEdca", "Enable station-count-adaptive EDCA contention windows", useAdaptiveEdca);
    cmd.Parse(argc, argv);

    NS_ABORT_MSG_IF(nStas == 0, "nStas must be at least 1");
    NS_ABORT_MSG_IF(simTime <= warmupTime, "simTime must be greater than warmupTime");
    NS_ABORT_MSG_IF(seed == 0, "seed must be non-zero");

    RngSeedManager::SetSeed(seed);
    RngSeedManager::SetRun(run);

    NodeContainer apNode;
    apNode.Create(1);
    NodeContainer staNodes;
    staNodes.Create(nStas);

    // Arrange stations in a small circle around the AP so there are no hidden stations
    MobilityHelper mobility;
    Ptr<ListPositionAllocator> posAlloc = CreateObject<ListPositionAllocator>();
    posAlloc->Add(Vector(0.0, 0.0, 0.0)); // AP at center
    const double radius = 5.0;
    for (uint32_t i = 0; i < nStas; ++i)
    {
        double angle = (2.0 * M_PI * static_cast<double>(i)) / static_cast<double>(nStas);
        posAlloc->Add(Vector(radius * std::cos(angle), radius * std::sin(angle), 0.0));
    }
    mobility.SetPositionAllocator(posAlloc);
    mobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    mobility.Install(apNode);
    mobility.Install(staNodes);

    // 802.11a at 5 GHz: Data frames at 24 Mb/s, Control frames (ACK) at 6 Mb/s, RTS/CTS disabled
    WifiHelper wifi;
    wifi.SetStandard(WIFI_STANDARD_80211a);
    wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager",
                                   "DataMode",
                                   StringValue("OfdmRate24Mbps"),
                                   "ControlMode",
                                   StringValue("OfdmRate6Mbps"),
                                   "RtsCtsThreshold",
                                   UintegerValue(65535));

    YansWifiChannelHelper wifiChannel = YansWifiChannelHelper::Default();
    YansWifiPhyHelper wifiPhy;
    wifiPhy.SetChannel(wifiChannel.Create());

    WifiMacHelper wifiMac;
    Ssid ssid = Ssid("80211e-fig9");

    wifiMac.SetType("ns3::StaWifiMac",
                    "Ssid",
                    SsidValue(ssid),
                    "QosSupported",
                    BooleanValue(true));
    NetDeviceContainer staDevices = wifi.Install(wifiPhy, wifiMac, staNodes);

    wifiMac.SetType("ns3::ApWifiMac",
                    "Ssid",
                    SsidValue(ssid),
                    "QosSupported",
                    BooleanValue(true),
                    "BeaconGeneration",
                    BooleanValue(!disableBeacons));
    NetDeviceContainer apDevice = wifi.Install(wifiPhy, wifiMac, apNode);

    NetDeviceContainer allDevices;
    allDevices.Add(apDevice);
    allDevices.Add(staDevices);
    ApplyEdcaPolicy(allDevices, nStas, useAdaptiveEdca);

    InternetStackHelper stack;
    stack.Install(apNode);
    stack.Install(staNodes);

    Ipv4AddressHelper address;
    address.SetBase("10.1.1.0", "255.255.255.0");
    Ipv4InterfaceContainer apInterface = address.Assign(apDevice);
    Ipv4InterfaceContainer staInterfaces = address.Assign(staDevices);

    struct AcSpec
    {
        std::string name;
        uint16_t basePort;
        uint8_t tos;
    };

    const std::vector<AcSpec> acSpecs = {
        {"AC_VO", 5000, 0xc0}, // Voice (highest priority)
        {"AC_VI", 5100, 0x80}, // Video
        {"AC_BE", 5200, 0x00}, // Best effort
        {"AC_BK", 5300, 0x20}, // Background (lowest priority)
    };

    const double perStreamBps = perStreamKbps * 1e3;
    const double meanInterArrivalSec = (static_cast<double>(packetSize) * 8.0) / perStreamBps;

    std::map<uint16_t, std::string> portToAcName;
    ApplicationContainer sinkApps;

    uint32_t streamIdx = 0;
    // Each STA transmits 4 uplink streams (one per AC) to the AP with Poisson arrivals
    for (const auto& ac : acSpecs)
    {
        for (uint32_t s = 0; s < nStas; ++s)
        {
            uint16_t port = static_cast<uint16_t>(ac.basePort + s);
            portToAcName[port] = ac.name;

            InetSocketAddress sinkAddr(Ipv4Address::GetAny(), port);
            PacketSinkHelper sinkHelper("ns3::UdpSocketFactory", sinkAddr);
            sinkApps.Add(sinkHelper.Install(apNode.Get(0)));

            if (perStreamBps > 0.0)
            {
                Ptr<ExponentialRandomVariable> expRv = CreateObject<ExponentialRandomVariable>();
                expRv->SetStream(100 + streamIdx++);

                Ptr<PoissonUdpSender> sender = CreateObject<PoissonUdpSender>();
                sender->Setup(InetSocketAddress(apInterface.GetAddress(0), port),
                              packetSize,
                              meanInterArrivalSec,
                              ac.tos,
                              expRv);
                staNodes.Get(s)->AddApplication(sender);
                sender->SetStartTime(Seconds(0.5));
                sender->SetStopTime(Seconds(simTime));
            }
        }
    }

    sinkApps.Start(Seconds(0.0));
    sinkApps.Stop(Seconds(simTime));

    FlowMonitorHelper flowmonHelper;
    Ptr<FlowMonitor> monitor = flowmonHelper.InstallAll();
    Ptr<Ipv4FlowClassifier> classifier =
        DynamicCast<Ipv4FlowClassifier>(flowmonHelper.GetClassifier());

    Simulator::Schedule(Seconds(warmupTime), &FlowMonitor::ResetAllStats, monitor);

    Simulator::Stop(Seconds(simTime));
    Simulator::Run();

    monitor->CheckForLostPackets();
    FlowMonitor::FlowStatsContainer stats = monitor->GetFlowStats();

    std::map<std::string, double> rxBytesPerAc;
    for (const auto& ac : acSpecs)
    {
        rxBytesPerAc[ac.name] = 0.0;
    }

    for (const auto& kv : stats)
    {
        Ipv4FlowClassifier::FiveTuple tuple = classifier->FindFlow(kv.first);
        if (tuple.destinationAddress == apInterface.GetAddress(0))
        {
            auto it = portToAcName.find(tuple.destinationPort);
            if (it != portToAcName.end())
            {
                rxBytesPerAc[it->second] += static_cast<double>(kv.second.rxBytes);
            }
        }
    }

    const double measureDuration = simTime - warmupTime;
    const double totalOfferedPerAcMbps = (nStas * perStreamKbps) / 1000.0;
    std::cout << "Stations: " << nStas << " (offered per AC: " << totalOfferedPerAcMbps
              << " Mb/s, seed=" << seed << ", run=" << run << ")\n";
    for (const auto& ac : acSpecs)
    {
        double throughputMbps = (rxBytesPerAc[ac.name] * 8.0) / (measureDuration * 1e6);
        std::cout << "  " << ac.name << " throughput: " << std::fixed << std::setprecision(4)
                  << throughputMbps << " Mb/s\n";
    }

    Simulator::Destroy();
    return 0;
}