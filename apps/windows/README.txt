Biosphere CPU development kit for Windows x64

This unsigned build requires the Visual C++ x64 runtime. Install Python
3.10+ for the diagnostics and analysis client. Open PowerShell in this
folder and run the following commands. The second requires Life and a
new output folder. It runs both boundary conditions for 48 ticks and
retains the requests, checkpoints and evidence outside this installation.

python -I -B bin/biosphere-doctor.py
python -I -B bin/biosphere-doctor.py --life "$HOME/Biosphere example"

Expected final counts are 5 on the torus and 4 against the fixed wall.
The diagnostic checks file hashes and runs native CPU preflight for
each selected grid and hypergraph worker. Hashes detect accidental
changes. Obtain this kit only from a trusted build.

Component support
  Core          Campaign CLI, compiler, diagnostics, sample plugin source
  Life          CPU Life worker and boundary example
  Field         CPU Gray-Scott worker
  Hypergraph    CPU ordered rewrites
  Neural        Developmental neural reference
  Rules         Binary rule execution
  Projection    Synchronous Life and field projections
  Trace         Diagnostic CPU causal recording
  Analysis      C reader, import library and Python measurement client

Run a campaign with the matching worker installed. The CLI includes
SQLite 3.55.0. Choose new output directories outside the kit.

./bin/biosphere.exe run share/biosphere/examples/life.yaml "$HOME/Life campaign"
./bin/biosphere.exe query "$HOME/Life campaign" 0 4 --selected

Run the included live adapter with a trusted Python installation.

$env:BIOSPHERE_PYTHON = python -c "import sys; print(sys.executable)"
$live = "share/biosphere/examples/live"
./bin/biosphere.exe run "$live/stateful.yaml" "$HOME/Walk" --engine "$live/stateful.py"
./bin/biosphere.exe inspect "$HOME/Walk" latest

Python project scheduling, Studio and GPU workers remain unavailable.

To build the sample observer DLL and test the installed C ABI, install
CMake 3.25+ and Visual Studio C++ tools and run

cmake -S sample -B "$HOME/Biosphere sample build" -A x64
cmake --build "$HOME/Biosphere sample build" --config Release
ctest --test-dir "$HOME/Biosphere sample build" -C Release

Stop clients and workers before removal. Use Windows Settings > Apps >
Installed apps > Biosphere CPU Development > Uninstall. Keep all research
data outside this directory. Use a new directory for each installation.
