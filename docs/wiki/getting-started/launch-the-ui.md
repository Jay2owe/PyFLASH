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

[Try the simulated example](../app.md).

## Example to inspect

![Superplot with synthetic data](../gallery/images/plot_superplot.svg){ loading=lazy }

**Superplot.** Compare individual observations with their sample summaries. [See the example and settings](../functions/plot_superplot.md).
