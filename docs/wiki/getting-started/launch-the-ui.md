# Open the PyFLASH app

Open **Command Prompt** from the Windows Start menu. If you see Python's
`>>>` prompt, type `exit()` first. Run the commands below at the
Command Prompt, where the line starts with a folder name such as `C:\Users\Owner>`.

## Install once

```cmd
python -m pip install "PyFLASH-analysis[ui]"
```

If pip says `Requirement already satisfied`, go straight to the launch command.

## Open PyFLASH

```cmd
python -m PyFLASH.ui
```

PyFLASH opens its interface. If the app prints a **Local URL** in the
terminal, you can open that address in your browser. Keep Command Prompt
open while you use the app. Press **Ctrl+C** in Command Prompt to stop it.

On PyFLASH 0.3.1 and earlier, use `pyflash-ui` from Command Prompt. If
Windows cannot find that command, use:

```cmd
python -c "from PyFLASH.ui import main; main()"
```

## Use PyFLASH in Python

For a script or notebook, use the following import:

```python
import PyFLASH
```

Opening the app requires only the launch command above.

## Next

- [Installation and Python versions](installation.md)
- [First batch](first-batch.md)
- [First plot spec](first-plot-spec.md)
