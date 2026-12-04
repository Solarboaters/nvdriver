# Hardware monitoring build regression

`test_hwmon_config.py` compiles the complete production C adapter and its header
against three prepared kernel header trees. It checks that all six public PCI
adapter entry points exist, that disabled monitoring leaves no hwmon imports,
and that both built-in and modular monitoring retain the two hwmon API imports.
It also rejects header trees whose `.config` and generated C configuration
disagree. No kernel configuration is changed and no module is loaded.

```sh
python3 tests/kernel-module-gate/test_hwmon_config.py \
  --disabled /path/to/headers-with-CONFIG_HWMON-disabled \
  --builtin /path/to/headers-with-CONFIG_HWMON-y \
  --modular /path/to/headers-with-CONFIG_HWMON-m \
  --cc /path/to/compatible-gcc
```

Use genuinely prepared headers, not a header tree with only `.config` edited.
The compiler must support the target kernel's flags and any enabled GCC plugins.
The script prints the build output and verified symbols as JSON. A configuration,
compile or symbol mismatch exits nonzero; missing prerequisites are not a pass.

This is a focused object-level regression. Separately run `make modules` against
each target to exercise MODPOST, dependency generation and the module audit.
For `CONFIG_HWMON=m`, `modinfo -F depends kernel-open/nvidia_rs.ko` should include
`hwmon`; for `n` and `y`, it should not. These are build checks, not validation of
live sensor readings.

Validated on PR #509 head `5004997707085170636fbf921feabb47abe8f4a3`:

| State | Prepared kernel headers | Focused regression | Full build and module audit |
|---|---|---|---|
| Disabled | Debian `6.12.117+deb13-cloud-amd64` | Pass | Pass |
| Built-in | Debian `6.12.117+deb13-amd64` | Pass | Pass |
| Modular | Alpine `6.12.120-0-virt` | Pass | Pass |

The baseline `e51e0ac86e30fc6e505c94d7a06e5f09abe620f1` fails both the disabled
regression and the full disabled build with the two undefined hwmon symbols.
Changing the guard to `#ifdef CONFIG_HWMON` deliberately makes the modular
regression fail, showing that it catches accidental omission of modular support.
Both controls were temporary; the proposed production patch was restored.

Build tools: Rust 1.100.0 and GCC 14.2.0. The focused matrix used Alpine's GCC;
the full Debian builds used Ubuntu's GCC 14.2.0 and the full Alpine build used
Alpine's GCC 14.2.0. Header configs and symbol tables were supplied by their
distribution packages. Alpine module BTF generation was skipped by Kbuild
because the header package contains no `vmlinux`. No modules were installed or
loaded; no GPU, sensor or running-driver behaviour was tested.
