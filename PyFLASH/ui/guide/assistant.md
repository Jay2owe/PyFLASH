# The assistant

When PyFLASH is started with its assistant installed (`pyflash-ui` with the optional ai-ify package),
an assistant panel opens beside the app. You can ask it in plain English for any plot or pipeline the
app offers; it runs the same package functions and keeps every result.

- **Ask for a figure**: for example "bar plot of every Iba1 measurement, WT against KO". The assistant
  chooses the function and its inputs, runs it on the data you have open, and shows the result.
- **Ask about your work**: "what is loaded?", "which plots can show a relationship?", "is anything
  still running?". It reads the app's current state without changing it.
- **Every run is recorded**: each answer that makes something writes a new output folder with the
  figure, its numbers and the equivalent Python script, so you can repeat it without the assistant.

The assistant uses your AI subscription and sends your requests to that service. Turn it off by
starting PyFLASH with `PYFLASH_AI=0`. The tutorials about the assistant appear only when it is on.
