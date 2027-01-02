"""Extract NFStream flows from an existing or newly captured loopback PCAP."""

import argparse
import importlib.util
import platform
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PCAP = Path("captures/loopback_capture.pcap")
AUDIT_METADATA_COLUMNS = (
	"scenario",
	"flow_id",
	"num_msgs",
	"pad_bytes",
	"applied_delay_mean_ms",
)


def positive_seconds(value):
	seconds = float(value)
	if seconds <= 0:
		raise argparse.ArgumentTypeError("must be greater than zero")
	return seconds


def parse_args():
	parser = argparse.ArgumentParser(
		description="Capture loopback MQTT traffic with tcpdump and extract PCAP flows with NFStream."
	)
	parser.add_argument(
		"--input-pcap",
		type=Path,
		default=DEFAULT_PCAP,
		help="Input PCAP path (default: captures/loopback_capture.pcap).",
	)
	parser.add_argument(
		"--output-csv",
		type=Path,
		default=None,
		help="NFStream flow CSV path (default: <input-pcap-stem>_nfstream_flows.csv).",
	)
	parser.add_argument(
		"--capture-seconds",
		type=positive_seconds,
		default=None,
		help="Capture loopback traffic for this many seconds before extracting flows.",
	)
	parser.add_argument(
		"--interface",
		default=None,
		help="Loopback interface override (defaults to lo, lo0, or the Npcap loopback adapter).",
	)
	parser.add_argument(
		"--diagnostic-only",
		action="store_true",
		help="Report tool/PCAP availability without capturing or writing flow data.",
	)
	return parser.parse_args()


def project_path(path):
	path = path.expanduser()
	return path if path.is_absolute() else PROJECT_ROOT / path


def loopback_interface():
	system = platform.system()
	interfaces = {
		"Linux": "lo",
		"Darwin": "lo0",
		"Windows": r"\Device\NPF_Loopback",
	}
	return interfaces.get(system)


def load_nfstream():
	try:
		from nfstream import NFStreamer
	except (ImportError, OSError) as exc:
		return None, exc
	return NFStreamer, None


def capture_loopback(tcpdump_path, pcap_path, interface, seconds):
	pcap_path.parent.mkdir(parents=True, exist_ok=True)
	command = [
		tcpdump_path,
		"-i", interface,
		"-nn",
		"-s", "0",
		"-U",
		"-w", str(pcap_path),
	]
	try:
		process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
	except OSError as exc:
		raise RuntimeError(f"could not start tcpdump: {exc}") from exc

	stopped_by_timer = False
	try:
		process.wait(timeout=seconds)
	except subprocess.TimeoutExpired:
		stopped_by_timer = True
		process.terminate()
		try:
			process.wait(timeout=10)
		except subprocess.TimeoutExpired:
			process.kill()
			process.wait()

	error_output = process.stderr.read().strip() if process.stderr else ""
	if not stopped_by_timer and process.returncode != 0:
		detail = f": {error_output}" if error_output else ""
		raise RuntimeError(f"tcpdump exited with status {process.returncode}{detail}")
	if not pcap_path.is_file() or pcap_path.stat().st_size == 0:
		raise RuntimeError(f"tcpdump did not produce a non-empty PCAP at {pcap_path}")


def main():
	args = parse_args()
	pcap_path = project_path(args.input_pcap)
	output_csv = project_path(args.output_csv) if args.output_csv else pcap_path.with_name(
		f"{pcap_path.stem}_nfstream_flows.csv"
	)
	tcpdump_path = shutil.which("tcpdump")
	nfstream_class, nfstream_error = load_nfstream()

	if args.diagnostic_only:
		print(f"tcpdump: {'available at ' + tcpdump_path if tcpdump_path else 'not available on PATH'}")
		print(f"NFStream: {'available' if nfstream_class else f'unavailable ({nfstream_error})'}")
		print(f"Input PCAP: {'present' if pcap_path.is_file() else 'not present'} ({pcap_path})")
		print("No capture or extraction was performed.")
		print("proxy_cli.py logs are socket-level diagnostics, not PCAP-derived flow data.")
		print("Non-training audit metadata fields: " + ", ".join(AUDIT_METADATA_COLUMNS))
		return 0

	if pcap_path.suffix.lower() not in {".pcap", ".pcapng"}:
		print(f"ERROR: input must be a .pcap or .pcapng file: {pcap_path}", file=sys.stderr)
		return 2

	if nfstream_class is None:
		print(
			f"ERROR: NFStream is unavailable in this environment ({nfstream_error}). "
			"Install NFStream for this OS/Python environment to extract PCAP flows.",
			file=sys.stderr,
		)
		return 2

	if args.capture_seconds is not None:
		if not tcpdump_path:
			print(
				"ERROR: --capture-seconds requires tcpdump on PATH; install tcpdump/Npcap "
				"or provide an existing PCAP with --input-pcap.",
				file=sys.stderr,
			)
			return 2
		interface = args.interface or loopback_interface()
		if not interface:
			print(
				"ERROR: no default loopback interface is known for this OS; pass --interface.",
				file=sys.stderr,
			)
			return 2
		print(f"Capturing loopback interface {interface} for {args.capture_seconds:g}s; generate MQTT traffic now.")
		try:
			capture_loopback(tcpdump_path, pcap_path, interface, args.capture_seconds)
		except RuntimeError as exc:
			print(f"ERROR: {exc}", file=sys.stderr)
			return 2
	if not pcap_path.is_file():
		print(f"ERROR: input PCAP does not exist: {pcap_path}", file=sys.stderr)
		return 2

	try:
		flows = nfstream_class(source=str(pcap_path), statistical_analysis=True).to_pandas()
		output_csv.parent.mkdir(parents=True, exist_ok=True)
		flows.to_csv(output_csv, index=False)
	except (OSError, ValueError, RuntimeError) as exc:
		print(f"ERROR: NFStream extraction failed for {pcap_path}: {exc}", file=sys.stderr)
		return 2

	print(f"Saved NFStream-derived flows to {output_csv} (shape: {flows.shape})")
	print("Non-training audit metadata fields: " + ", ".join(AUDIT_METADATA_COLUMNS))
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
