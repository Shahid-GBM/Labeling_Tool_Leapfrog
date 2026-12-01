LEAPFROG LABEL TOOL
===================
Files:
  label_tool.py          - the program (needs only plain Python, no packages)
  crossing_01_grid.csv   - ready-made grid for crossing_01
                           (E 460900-461200, N 5505120-5505200, elev 70-130)

MAC COMMANDS
------------
Put this folder anywhere (e.g. home folder), then:

  cd ~/Leapfrog_Label_Code
  python3 label_tool.py grid            <- Step 1: asks name + 6 extents, makes <name>_grid.csv
  python3 label_tool.py final <export>.csv   <- Step 2: after Leapfrog evaluate+export

(On Windows use "python" instead of "python3".)

WORKFLOW PER CROSSING
---------------------
1. python3 label_tool.py grid                     -> <name>_grid.csv
2. Leapfrog: Points folder -> Import Points -> the grid csv
3. Right-click points -> Evaluations -> tick geological model
4. Right-click points -> Export -> CSV (include the evaluated layer column)
5. python3 label_tool.py final <name>_export.csv  -> <name>_export_FINAL.csv
6. Leapfrog: Import Points -> the FINAL csv
   - display column = layer field, labels ON
7. Section Layout: add the points object
   - set projection distance ~5-10 m
   - enable labels there, layer column selected

Density tuning (bigger = fewer labels):
  python3 label_tool.py final export.csv --xy 35 --z 10

For crossing_01: skip step 1, import crossing_01_grid.csv directly.
