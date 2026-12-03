# CustomScope

A Windows desktop app for viewing signals from a DST - 05. It can show both channels, calculate basic signal measurements, save captures, and export reports.

## What you need

- A Hantek 6022BE boad connected to your computer by USB.
- The official Hantek SDK folder containing `HTMarch.dll`.
- 64-bit and 32-bit Python 3.10 installed.
- An internet connection for the first setup, so Python can download the required packages.

This project uses 64-bit Python for the app and 32-bit Python to communicate with the Hantek SDK.

## Set it up

1. Extract the project folder somewhere you can write to, such as Documents.
2. Close the original Hantek software and connect the oscilloscope by USB.
3. Double-click `setup.bat`. It creates the app environment and records the location of 32-bit Python.
4. When setup finishes, double-click `start.bat`.
5. Check the Hantek SDK file path in the app. Use **Browse** if `HTMarch.dll` is somewhere else.
6. Click **Start / Connect**.

## Using the app

- Choose the channel ranges, sample rate, and trigger settings in the controls.
- Use **Autoscale**, zoom, or pan to adjust the waveform view.
- Switch between the two-channel view, channel difference, frequency spectrum, and XY view.
- The app calculates measurements such as maximum, minimum, peak-to-peak, RMS, frequency, period, and duty cycle.
- Save a test or record a series of captures, then find them under **Customer / equipment history**.
- Export the current capture as CSV, PDF, or PNG.

Recordings are a series of separate captures. They are not a continuous recording of every sample.

## Voltage and timing

At first, waveforms are shown as raw SDK counts. The app does not assume that counts equal volts. To display volts, capture two safe, stable DC reference voltages that you have measured independently, and enter both using **Capture known DC reference point**. Use the same channel, range, probe setting, and sample rate for both points.

The displayed sample rate comes from the SDK. Compare timing with the original Hantek software or another reliable reference before confirming a rate in the app. These checks are saved as software settings; they do not calibrate the oscilloscope.

## Safety

Start with low-voltage, isolated signals. Oscilloscope grounds may be connected to your computer and to each other. Do not connect a probe ground to mains, a live motor circuit, or another hazardous voltage. Probe attenuation does not make an unsafe connection safe.

Check measurements against a reliable reference before using them in a report. This project is not a certified measuring instrument and does not replace safe electrical procedures.

## Where data is saved

App settings and saved test captures are stored in:

`%LOCALAPPDATA%\HantekCustomScope`

Back up this folder with the app closed if you need to keep the data.

## Project files

- `main.py` starts the app.
- `ui/` contains the desktop interface.
- `hardware/` communicates with the Hantek SDK.
- `acquisition/` passes data between the app and the hardware worker.
- `signal_processing/` analyzes waveforms and measurements.
- `database/` saves captures and test history.
- `reports/` creates CSV and PDF exports.
- `setup.bat` and `start.bat` set up and launch the app.
- `tests/` contains automated checks for calculations and data handling.

## If something goes wrong

- Make sure the original Hantek software is closed.
- Check the USB connection and the path to `HTMarch.dll`.
- Confirm that the 32-bit Python path shown in the app points to a 32-bit Python installation.
- If acquisition reports an SDK error, note the exact message and check the Hantek device and SDK setup.
