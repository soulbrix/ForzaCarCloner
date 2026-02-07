# ForzaCarCloner
A Windows-only toolset for Forza Motorsport 4 (Xbox 360) that lets you clone cars and edit car/engine data inside the game’s .SLT (SQLite) databases.

## A word of warning
I cannot code, so almost all of this app was created using ChatGPT. I simply fed it my knowledge of how the SLT file works and the connections between the cars.

⚠️ Offline modding / research use only.

**Always back up your original files.** I cannot take responsibility for lost or corrupted data.

# What this does (core features)
## 🚗 Car Cloner (main workflow)

- Clone any car from MAIN or DLC SLTs into the MAIN SLT

- Auto-handles all dependent tables (upgrades, physics, body data, etc.)

- Uses a Year marker (default 6969) to identify cloned cars

- Prevents ID collisions and creates timestamped backups

- Optional DLC folder scan (automatically reads all .slt files inside)

- Filter by car name or ID


## 🧰 Quick Tweaks

- Edit common values without deep DB knowledge:

  - Data_Car (weight, drivetrain-related IDs, etc.)

  - Data_CarBody (ride height, track width, front/rear)

  - Changes apply directly to the selected car with backup protection

## 🔍 Integrity Check

- Scans cloned cars for common issues:

  - Missing Data_CarBody

  - Missing stock engine mapping

- Reports problems without modifying data

## 🔧 Engine Lab

- Lists engines across MAIN + DLC SLTs

- Edit engine properties:

  - Aspiration, cylinders, configuration, variable timing

  - Carbureted / Diesel / Rotary flags

  - EngineName (text)

  - MediaName (sound)

  - Compression and boost fields

  - Clone engines into MAIN and set as stock engine for a car

//

## How cloning works

1. Open App and select Cloner tab.
2. Click Select MAIN gamedb.slt and select your FM4 DB file. Note: You will need to extract ISO files first.
   - Optionally, click Select DLC folder to select Xenia's FM4 DLC folder and scan for secondary DB files.
3. Search for a specific car to be cloned.
4. Click Clone selected car.
5. The cloned car should appear with a star symbol.

**Notes:**
- Cloned cars will always have a CarID of 2000 and up to avoid conflicts with DLC cars.
- Cloned cars will have a year marker of 69696 so you can differentiate them in-game. You can change this to something else, but it's not possible to change the car name itself without creating a new string in a different file, which is out of scope for now.
- The Preset options should clone cars with specific settings changed, but these are untested.

## What's in the Quick Tweaks tab

You can use this tab to change a small set of parameters for a car.
1. Pick a car in the Cloner screen.
2. In the Quick Tweaks tab, click Load from selected car at the bottom.
3. Change what you want, and then click Apply tweaks to selected car.

**Notes:**
- Stock Ride Height and Track values have been tested. You can use Track values to simulate spacers on wheels (that was one of the reasons to create this app in the first place).
- Weight Distribution and Curb Weight are untested. I'm not sure if these are values just to be shown in the UI, or if they affect the car's physics.
- Same with the other options.

## What's in the Tools tab
- You can delete all cloned cars in one click, and also delete by year marker.
- There's an integrity checker.
- There is also a Randomizer to create randomized cloned cars.
  - All options should be self-explanatory, but I haven't focused much on them, so they are mostly untested.

## Constructor 
To be developed - The idea is to have a full car editor here, but it might be better to separate it into its own app.

## Engine Lab

This is where you can clone and change some parameters on Forza's engines. It is recommended that you clone an engine first and then do the changes on the cloned versions.

1. Click Refresh engine list, and then select a specific engine in the dropdown menu.
2. Click Clone Selected engine into MAIN. New EngineID should be automatically assigned, but be careful with overwrites.
3. Select the Cloned engine in the dropdown menu, and click Load fields from selected engine.
4. Change parameters as needed, and then click Apply edits to selected engine.
5. Now select a car in the Cloner tab, come back to Engine Lab, select the Edited engine and click Assign selected engine to selected car.

**Notes:**
- I haven't noticed crashes due to specific settings or edits, but bear in mind there might be crashes due to weird combinations or extreme settings.
- 

# Build (Windows)

- Requires Python 3.10+ and PyInstaller.

```
pip install pyinstaller
pyinstaller --onefile --windowed app.py --name ForzaCarCloner
```

# Safety notes

- Every write creates a timestamped SLT backup

- No telemetry, no network access

- Works on local files only

# Disclaimer

**This project is not affiliated with Turn 10 Studios or Microsoft.**
**For educational and modding purposes only.**


