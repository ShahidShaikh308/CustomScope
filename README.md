# Hantek CustomScope — Windows 11 / Hantek 6022BE

Real dual-channel acquisition through your manufacturer-provided **32-bit HTMarch.dll**.
The main application remains 64-bit. No driver installation, firmware flashing,
calibration writes, Zadig or WinUSB replacement. No simulated waveform in the application.

## Install and run
1. Extract this project ZIP to a normal writable folder (for example, Documents).
2. Keep your original SDK in its existing folder. For your setup the default DLL is
   `%USERPROFILE%\Downloads\HT6022_SDK\HT6022_SDK\Hantek6022BE\HTMarch.dll`.
3. Double-click **setup.bat**. It creates a 64-bit virtual environment with Qt, PyQtGraph,
   NumPy, SciPy and ReportLab, and identifies the installed 32-bit python.exe.
   Requires both already-installed Python 3.10 interpreters and package download access.
4. Close the original Hantek application. Connect the 6022BE via USB.
   Double-click **start.bat**, check the DLL path, and click **Start / Connect**.
   If your DLL is elsewhere, Browse to the official HTMarch.dll.
5. Use Auto trigger, 1 V/div on both channels, 1 MSa/s, and 1× probe if that matches your
   physical probe. A successful actual frame is labeled LIVE. SDK errors are reported,
   never replaced with fabricated data. Stop / Disconnect ends the worker.

Manual setup in Command Prompt:

```bat
py -3.10-64 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
py -3.10-32 -c "import sys; print(sys.executable)" > worker_python.txt
.venv\Scripts\python.exe main.py
```

Python 3.10 is legacy; the above matches your verified installations. Migrate
the main application and worker to supported Windows interpreter releases after testing.

## First test and voltage conversion
- **Only test low-voltage, isolated, ground-referenced signals initially.**
  USB oscilloscope grounds may be common with the PC and each other. Never clip a
  probe ground onto a floating/mains/hot node. Do not connect this setup directly to
  mains, motor surge-test high voltage, an inverter output or a live motor power circuit.
  Use appropriately rated, isolated measurement hardware and qualified procedures
  for hazardous voltages. The probe attenuation setting is not a safety rating.
- For the ESP32 test connect CH1 tip to GPIO13 and ground to board GND, with the
  probe factor matching the hardware. Test using the known working firmware.
  Compare frequency, period, duty cycle, min/max and Vpp with original software.
- The SDK documentation identifies the buffer type but a validated conversion
  from SDK sample counts to volts was not available. Therefore **raw counts** are
  displayed initially, not fabricated voltage values. Frequency/time uses the
  documented nominal sample rate and is labeled unverified.
- Use two distinct, safe, stable DC voltages, independently measured by a reliable
  reference (e.g. a DMM). Start acquisition in Auto, wait for stable data, then Stop.
  Click **Capture known DC reference point**, choose CH1 or CH2 and type the measured
  voltage at the probe tip. Repeat for the second voltage at the same channel, physical
  probe factor, voltage range and sample rate. The application estimates V = gain ×
  SDK count + offset, including polarity. Repeat for CH2 and each combination used.
  The two-point scale is a software reference only; it never writes device calibration.
  Coefficients are retained with reference points and the SDK's calibration block.
  Verify voltages on a third reference and on the ESP32 square wave before use.
- For each sample rate, compare measured frequency and period against the original
  application or reliable reference. Click **Confirm timebase comparison** only after
  doing that. Acquire a fresh frame to apply the recorded comparison status.
- Do not confuse the ESP32's nominal 3.3 V and nominal 1 kHz with calibrated standards.
  Before using a new range/probe/rate repeat voltage and timing checks. Confirm both
  channels, waveform polarity, sample spacing, amplitude, clipping and trigger behavior.
  These checks are prerequisites for customer reporting; the program is not a certified
  instrument, and does not detect all clipping/aliasing/accuracy problems.

## Features
- Actual CH1 + CH2 captures (10,000 displayed samples per channel from SDK buffers).
- Hardware voltage/div, sample rate, SDK Auto/Normal/Single edge trigger (source, level
  0–255 SDK units, direction and position). View timebase, autoscale, zoom/pan.
  Voltage conversion is applied only to ranges with reference data. If both displayed
  channels have different units, both traces use counts; hide one to see the other in V.
- Automatic maximum, minimum, peak-to-peak, RMS, average, period, frequency, 10–90%
  rise/fall, positive pulse width and duty cycle, using interpolated edge crossings
  and noise hysteresis. Missing/under-resolved/certain irregular measurements show N/A;
  estimates depend on sampling rate, signal quality, threshold and number of cycles.
  Use an adequately sampled waveform with multiple periods; this initial estimator is
  intended for reasonably periodic signals, not general arbitrary transients.
- Live overlay, frozen reference overlay, voltage difference (requires V conversion
  on both channels), XY comparison, Hann-windowed FFT with DC removed, movable cursors.
- Customer/equipment/operator/remarks, capture timestamps, frame arrays, settings,
  measurements, reference coefficients and pass/fail stored locally in SQLite.
- Save test snapshots, record successive captured frames, search history by customer
  and equipment, reload and play frames (fixed 300 ms playback interval). Captures are
  **discrete frames, not gapless streaming**; throughput depends on SDK, USB and PC.
- PDF report with both waveform plots and measurements, PNG of the displayed plot,
  Excel-compatible CSV with measurements, limits and actual waveform samples.
- Limits: one metric per line, e.g. `CH1.frequency_hz,950,1050` or
  `CH2.peak_to_peak,3.1,3.5`. Blank one bound for a one-sided limit. Units: V, Hz, s,
  or %. Unqualified metrics cannot pass; no limits means NOT TESTED.
  A pass is a comparison with your configured limits, not a safety or calibration certificate.
- Test data and settings are stored in `%LOCALAPPDATA%\HantekCustomScope`. Back them up
  with the application closed. Recordings consume disk space; stop recording when done.

## Source layout
- main.py — 64-bit entry point
- hardware/sdk_worker.py — 32-bit official ctypes bridge
- acquisition/client.py — asynchronous private local process pipes
- signal_processing/analysis.py — signal calculations and test verdicts
- ui/window.py — PySide6 user interface
- database/store.py — SQLite, compressed raw frames and history
- reports/export.py — CSV and PDF generation
- tests/test_core.py — numerical and I/O tests (synthetic fixtures only in unit tests)
- setup.bat / start.bat — Windows setup and launcher

## Manufacturer SDK basis
The user supplied the exact header declarations and confirmed DLL loading in 32-bit
Python. Vendor examples and SDK manual mirrored at:
- https://manuals.plus/m/3f60686a83ad361ff76c1b370161c65041973b1cb45346a47806bd517463ea08
- https://manualmachine.com/hantek/ht6022be/24368715-sdk-manual-htmarch/
- https://www.hantek.com/products/detail/118
- https://www.hantek.com/Product/Hantek6000/Hantek6022BE_Manual.pdf

The worker uses stdcall signatures from HTMarch.h, device index 0, a 32-short
calibration read, documented gain/rate indices, and the vendor VB example's
buffer/display sizes and insertion mode. The manual and example differ on read
return handling, so this version accepts only positive read results as fresh
frames; zero is treated as waiting, negative as error. Both buffers must be
written for the first 10,000 samples. The manual does not document the returned
sample unit or guarantee gapless acquisition. SDK/firmware revision-specific
sample spacing and buffer interpretation must be verified on your device.
48 MSa/s is a nominal SDK option, not a claim of simultaneous sustained USB throughput.
No undocumented APIs are called. No DLL is bundled. Your original driver is retained.
If calibration reading or settings fail, do not force a return code; collect the error.

## Tests and remaining acceptance checks
Run offline numerical tests from project root after installing dependencies:
` .venv\Scripts\python.exe -m unittest discover -s tests -v `

The provided core tests cover DC, square-wave and ramp measurements, FFT amplitude,
limits, raw frame decoding, SQLite storage/replay, CSV and PDF creation.
The source was compiled and those tests passed in the development environment.
Qt dependencies could not be installed there, so the GUI and actual Windows DLL,
acquisition/trigger behavior, and real-instrument accuracy were not run here.
Run the initial Windows test above and compare against Hantek's original software
before making customer-facing reports. Report exact SDK error or unexpected values.
