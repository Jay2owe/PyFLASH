# FLASH object reference

The two-channel synthetic TIFF comes from [FLASH 5.4.0 demo data](https://github.com/Jay2owe/FLASH/tree/main/demo/data) under the [original licence](LICENSE). The Java capture calls the released FLASH interface at cutoff 100, measuring the unmodified second channel. Run capture.py with the TIFF, a system-separated Java classpath containing the three JARs in the hash manifest and a new empty destination path. Compare labels exactly and all table columns by integer object label to absolute tolerance 1e-9. This reference covers the native counter on one fixture only.
