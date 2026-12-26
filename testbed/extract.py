from nfstream import NFStreamer
import sys

pcap_path = sys.argv[1] if len(sys.argv) > 1 else r"captures\attack_50ms.pcap"
csv_path = pcap_path.replace(".pcap", ".csv")
df = NFStreamer(source=pcap_path, statistical_analysis=True).to_pandas()
df.to_csv(csv_path, index=False)
print(f"Saved {csv_path} -> shape: {df.shape}")
print("First 10 columns:", list(df.columns[:10]))
