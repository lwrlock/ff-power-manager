from __future__ import annotations

import json
import sys
import subprocess
from pathlib import Path

from .core import (
    CONFIG_PATH,
    SENSOR_CONFIG_PATH,
    atomic_json_write,
    load_config,
    load_sensor_config,
    _merge_valid,
    DEFAULT_CONFIG,
    DEFAULT_SENSOR_CONFIG,
)
from .power_apply import apply_current


SYSTEM_SENSOR_UNIT = "ff-presence-sensor.service"


def cmd_apply(mode: str | None = None) -> int:
    if mode in ('battery', 'ac'):
        from .core import apply, load_config
        apply(mode, load_config())
        sys.stdout.write(f"Applied profile: {mode}\n")
        return 0
    elif mode in ('power_saver', 'max_battery', 'maximum_battery'):
        from .core import apply, load_config, PRESETS
        cfg = load_config()
        cfg['battery'].update(PRESETS['battery']['maximum_battery'])
        apply('battery', cfg)
        sys.stdout.write("Applied profile: max_battery\n")
        return 0
    elif mode in ('performance', 'extreme_performance'):
        from .core import apply, load_config, PRESETS
        cfg = load_config()
        cfg['ac'].update(PRESETS['ac']['performance'])
        apply('extreme_performance', cfg)
        sys.stdout.write("Applied profile: extreme_performance\n")
        return 0
    elif mode in ('cool_quiet',):
        from .core import apply, load_config, PRESETS
        cfg = load_config()
        cfg['ac'].update(PRESETS['ac']['cool_quiet'])
        apply('ac', cfg)
        sys.stdout.write("Applied profile: cool_quiet\n")
        return 0
    elif mode in ('macbook_cool', 'silent_cool'):
        from .core import apply, load_config, PRESETS
        cfg = load_config()
        cfg['ac'].update(PRESETS['ac']['macbook_cool'])
        apply('ac', cfg)
        sys.stdout.write("Applied profile: macbook_cool\n")
        return 0
    elif mode in ('responsive', 'responsive_battery'):
        from .core import apply, load_config, PRESETS
        cfg = load_config()
        cfg['battery'].update(PRESETS['battery']['responsive'])
        apply('battery', cfg)
        sys.stdout.write("Applied profile: responsive_battery\n")
        return 0
    else:
        applied = apply_current()
        sys.stdout.write(f"Applied profile: {applied}\n")
        return 0


def cmd_save_config(data_str: str | None = None) -> int:
    if not data_str:
        data_str = sys.stdin.read()
    try:
        data = json.loads(data_str)
        if not isinstance(data, dict):
            raise ValueError("Config root must be a JSON object")
        valid = _merge_valid(DEFAULT_CONFIG, data)
        atomic_json_write(CONFIG_PATH, valid)
        return 0
    except Exception as exc:
        sys.stderr.write(f"Error saving config: {exc}\n")
        return 1


def cmd_save_and_apply(data_str: str | None = None) -> int:
    if cmd_save_config(data_str) != 0:
        return 1
    return cmd_apply()


def cmd_save_sensor(data_str: str | None = None) -> int:
    if not data_str:
        data_str = sys.stdin.read()
    try:
        data = json.loads(data_str)
        if not isinstance(data, dict):
            raise ValueError("Sensor config must be a JSON object")
        cur = load_sensor_config()
        val = float(data.get("silence_timeout", cur["silence_timeout"]))
        reports = int(data.get("present_confirm_reports", cur["present_confirm_reports"]))
        win = float(data.get("present_confirm_window", cur["present_confirm_window"]))
        atomic_json_write(
            SENSOR_CONFIG_PATH,
            {
                "silence_timeout": max(4.0, min(60.0, val)),
                "present_confirm_reports": max(1, min(5, reports)),
                "present_confirm_window": max(1.0, min(15.0, win)),
            },
        )
        return 0
    except Exception as exc:
        sys.stderr.write(f"Error saving sensor config: {exc}\n")
        return 1


def cmd_sensor_service(action: str) -> int:
    allowed = ("start", "stop", "restart", "status", "enable", "disable", "enable-now", "disable-now")
    if action not in allowed:
        sys.stderr.write(f"Invalid service action: {action}\n")
        return 1
    if action == "enable-now":
        cmd = ["/usr/bin/systemctl", "enable", "--now", SYSTEM_SENSOR_UNIT]
    elif action == "disable-now":
        cmd = ["/usr/bin/systemctl", "disable", "--now", SYSTEM_SENSOR_UNIT]
    else:
        cmd = ["/usr/bin/systemctl", action, SYSTEM_SENSOR_UNIT]
    res = subprocess.run(cmd)
    return res.returncode


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        sys.stderr.write("Usage: ff-power-helper <save-and-apply|save-config|save-sensor|apply|sensor-service> [args]\n")
        return 2

    action = args[0]
    if action == "apply":
        target = args[1] if len(args) > 1 else None
        return cmd_apply(target)
    elif action == "save-config":
        data_arg = args[1] if len(args) > 1 else None
        return cmd_save_config(data_arg)
    elif action == "save-and-apply":
        data_arg = args[1] if len(args) > 1 else None
        return cmd_save_and_apply(data_arg)
    elif action == "save-sensor":
        data_arg = args[1] if len(args) > 1 else None
        return cmd_save_sensor(data_arg)
    elif action == "sensor-service":
        subaction = args[1] if len(args) > 1 else "restart"
        return cmd_sensor_service(subaction)
    elif action == "set-turbo":
        from .core import set_turbo
        val = args[1].lower() in ('1', 'on', 'true', 'enable', 'enabled') if len(args) > 1 else True
        set_turbo(val)
        sys.stdout.write(f"Turbo set: {val}\n")
        return 0
    elif action == "set-epp":
        from .core import ALLOWED, set_epp
        val = args[1] if len(args) > 1 else 'balance_power'
        if val not in ALLOWED['epp']:
            sys.stderr.write(f"Invalid EPP value: {val}\n")
            return 2
        set_epp(val)
        sys.stdout.write(f"EPP set: {val}\n")
        return 0
    elif action == "set-lenovo":
        from .core import set_lenovo_feature
        feat = args[1] if len(args) > 1 else "conservation_mode"
        val = args[2] if len(args) > 2 else "1"
        if feat not in ("conservation_mode", "rapid_charge", "camera_power", "kbd_backlight", "fn_lock", "usb_charging", "platform_profile"):
            sys.stderr.write(f"Invalid hardware feature: {feat}\n")
            return 2
        success = set_lenovo_feature(feat, val)
        sys.stdout.write(f"Lenovo {feat} set to {val}: {'success' if success else 'failed'}\n")
        return 0 if success else 1
    elif action == "autoboost-service":
        subaction = args[1] if len(args) > 1 else "status"
        if subaction == "enable-now":
            return subprocess.run(['/usr/bin/systemctl', 'enable', '--now', 'ff-power-autoboost.service']).returncode
        elif subaction == "disable-now":
            return subprocess.run(['/usr/bin/systemctl', 'disable', '--now', 'ff-power-autoboost.service']).returncode
        elif subaction == "restart":
            return subprocess.run(['/usr/bin/systemctl', 'restart', 'ff-power-autoboost.service']).returncode
        elif subaction == "stop":
            return subprocess.run(['/usr/bin/systemctl', 'stop', 'ff-power-autoboost.service']).returncode
        sys.stderr.write(f"Invalid service action: {subaction}\n")
        return 2
    elif action == "drop-caches":
        try:
            subprocess.run(['/usr/bin/sync'], check=False)
            with open('/proc/sys/vm/drop_caches', 'w') as f:
                f.write('3\n')
            try:
                with open('/proc/sys/vm/compact_memory', 'w') as f:
                    f.write('1\n')
            except Exception:
                pass
            sys.stdout.write("Memory caches dropped successfully.\n")
            return 0
        except Exception as e:
            sys.stderr.write(f"Failed to drop caches: {e}\n")
            return 1
    else:
        sys.stderr.write(f"Unknown action: {action}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
