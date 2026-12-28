#!/usr/bin/env bash
set -euo pipefail

usage() {
	cat <<'EOF'
Usage: install_daily_timer.sh [--prefix DIR] [--enable] [--no-reload]

Copy oxipng-pybind-daily.service and oxipng-pybind-daily.timer into a systemd
user unit directory. Never creates symlinks into the git checkout.

Options:
  --prefix DIR   Install into DIR/systemd/user instead of
                 ${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user.
                 Implies --no-reload so scratch installs never touch systemd.
  --enable       Enable and start oxipng-pybind-daily.timer after copying
                 (only valid for live installs without --prefix).
  --no-reload    Skip `systemctl --user daemon-reload`.
  -h, --help     Show this help message.
EOF
}

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo_root=$(cd -- "$script_dir/.." && pwd)
unit_src_dir="$repo_root/systemd"

prefix=""
enable_timer=0
reload_systemd=1

while [ "$#" -gt 0 ]; do
	case "$1" in
	--prefix)
		if [ "$#" -lt 2 ] || [ -z "$2" ]; then
			echo "Error: --prefix requires a non-empty directory path." >&2
			exit 2
		fi
		prefix="$2"
		reload_systemd=0
		shift 2
		;;
	--enable)
		enable_timer=1
		shift
		;;
	--no-reload)
		reload_systemd=0
		shift
		;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		echo "Error: unknown argument: $1" >&2
		usage >&2
		exit 2
		;;
	esac
done

if [ -n "$prefix" ] && [ "$enable_timer" -eq 1 ]; then
	echo "Error: --enable cannot be combined with --prefix." >&2
	exit 2
fi

if [ -n "$prefix" ]; then
	target_dir="$prefix/systemd/user"
else
	target_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
fi

units=(
	"oxipng-pybind-daily.service"
	"oxipng-pybind-daily.timer"
)

install -d -m 0755 "$target_dir"

for unit in "${units[@]}"; do
	src="$unit_src_dir/$unit"
	dst="$target_dir/$unit"
	if [ ! -f "$src" ]; then
		echo "Error: missing source unit: $src" >&2
		exit 1
	fi
	if [ -L "$dst" ]; then
		rm -f "$dst"
	fi
	install -m 0644 "$src" "$dst"
done

if [ "$reload_systemd" -eq 1 ]; then
	systemctl --user daemon-reload
	if [ "$enable_timer" -eq 1 ]; then
		systemctl --user enable --now oxipng-pybind-daily.timer
	fi
fi

printf 'Installed %s units to %s\n' "${#units[@]}" "$target_dir"
