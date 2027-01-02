# Find the connection that drives a spike

Launch [Studio](../studio.md) and choose **NeuroLab** on Home. The scratch rig automatically runs the [two-cell circuit](../../examples/neuro-clamp.json) on CPU. Cell 0 drives cell 1 through two parallel contacts. The step supplies 400 pA for 12 ms starting at 1 ms. Its integrated charge is 4,800 fC. The window records 960 samples over 24 ms.

1. Choose **Jump to spike** and select the original spike of cell 1. The time cursor reads 13,925 µs. Voltage is already reset at that sample. Press Left on the slider to see the preceding 25 µs sample. Clicking or dragging the plot moves the same cursor.
2. Inspect **#10**. The source fires at 10,425 µs and its first delivery arrives 1,000 µs later. **Suppress & compare** replays a sham and drops that one delivery from a second copy of the same pending-event checkpoint. Look for **Sham matched original** and the two cell 1 traces. The target spike disappears.
3. Choose **#11**. This starts from the original again. Its 120 pA release arrives at 11,925 µs. Repeat the comparison. Cell 1 still spikes, now at 14,200 µs. In this recording contact 10 is necessary for a spike within the window. Contact 11 advances it by 275 µs. Neither result establishes how the circuit responds to other inputs.
4. **Export recording** saves the current comparison. Export before switching deliveries or editing a control. Choose Metal FP32 and **Run step** to repeat on an available Metal device. An unavailable device produces an error.

Use Tab or Shift-Tab to move focus, arrows to change choices and time, and Space to activate buttons. To try a negative control, change the clamp to cell 1. Cell 0 receives no drive, so there are no incoming deliveries to suppress.

## Recording format

The JSON document contains the native request and original run. A comparison adds the selected event, shared prefix and separate sham and suppressed suffixes under `fork`. Concatenate prefix and suffix streams once. Checkpoints contain the intervention journals. Frames carry voltage in mV and total charge in fC for the preceding interval in cell order. The clamped cell has no active synaptic input in this fixture, so its charge isolates the step. Spike crossing estimates and committed emission bins are both in µs. The raster uses the committed bins.

The native worker checks the saved state on resume. Studio requires exact sham agreement for all recorded streams, exactly one designated drop and identical remaining deliveries in this feed-forward model. Switching deliveries clears the old comparison. Editing a setting invalidates the recording. Closing the window discards unsaved results. This scratch workflow does not create a managed project.

## Reproduce the installed check

Use a [Release build](../clean.md), a fresh kit path and the [Studio Python environment](../studio.md). Run from the repository root.

```sh
python3 -B scripts/offline.py pack build/macos-metal build/rig-kit
kit=build/rig-kit/payload
QT_QPA_PLATFORM=offscreen python3 -I -B tests/contract/neuro_studio.py "$kit" --installed --qt
QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=2 python3 -I -B tests/contract/neuro_studio.py "$kit" --installed --qt --metal
"$kit/bin/biosphere" studio
```

The [contract](../../tests/contract/neuro_studio.py) uses keyboard events and supplies a temporary destination in place of the native save dialog. It verifies the serialized samples and branch journal. CTest runs the CPU service checks without Qt.
