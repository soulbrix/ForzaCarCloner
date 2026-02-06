# ForzaCarCloner
A Windows-only toolset for Forza Motorsport 4 (Xbox 360) that lets you safely clone cars, manage DLC dependencies, and edit car/engine data inside the game’s .SLT (SQLite) databases.

# A word of warning
I cannot code, so almost all of this app was created using ChatGPT. I simply fed it my knowledge of how the SLT file works and the connections between the cars.

⚠️ Offline modding / research use only.
Always back up your original files.

# What this does (core features)
# 🚗 Car Cloner (main workflow)

Clone any car from MAIN or DLC SLTs into the MAIN SLT

Auto-handles all dependent tables (upgrades, physics, body data, etc.)

Uses a Year marker (default 6969) to identify cloned cars

Prevents ID collisions and creates timestamped backups

Optional DLC folder scan (automatically reads all .slt files inside)

Filter to show only cloned cars

Sort the car list by different columns

# 🧰 Quick Tweaks

Edit common values without deep DB knowledge:

Data_Car (weight, drivetrain-related IDs, etc.)

Data_CarBody (ride height, track width, front/rear)

Changes apply directly to the selected car with backup protection

# 🔍 Integrity Check

Scans cloned cars for common issues:

Missing Data_CarBody

Missing stock engine mapping

Reports problems without modifying data

# 🔧 Engine Lab

Lists engines across MAIN + DLC SLTs

Edit engine properties:

Aspiration, cylinders, configuration, variable timing

Carbureted / Diesel / Rotary flags

EngineName (text)

MediaName (sound)

Compression and boost fields (where present)

Clone engines into MAIN and set as stock engine for a car

//

# How cloning works (high level)

Select MAIN SLT

(Optional) Select a DLC folder

Choose a donor car

Pick a new CarID (auto-suggested)

Clone → all required rows are duplicated and remapped

Test in-game

Clones always end up in the MAIN SLT.

# Constructor 
To be developed



# Build (Windows)

Requires Python 3.10+ and PyInstaller.

pip install pyinstaller
pyinstaller --onefile --windowed app.py --name ForzaCarClonerFull

# Safety notes

Every write creates a timestamped backup

No telemetry, no network access

Works on local files only

# Disclaimer

This project is not affiliated with Turn 10 Studios or Microsoft.
For educational and modding purposes only.
