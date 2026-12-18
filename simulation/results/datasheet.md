Base demand with press busy power x 0.5 (100 seeds). Means per policy:

| policy   |   lead_time_h |   on_time_rate |   kwh_per_1000_good |   eur_per_1000_good |   press_kwh_per_kg |   maintenance_h |   escaped_ppm |   oee |
|:---------|--------------:|---------------:|--------------------:|--------------------:|-------------------:|----------------:|--------------:|------:|
| FCFS     |       201.488 |          0.952 |               9.936 |               1.014 |              1.573 |         571.902 |       463.348 | 0.82  |
| SETUP+PM |       199.937 |          0.951 |               9.867 |               1.007 |              1.572 |         363.915 |       404.317 | 0.838 |
| PRED-MO  |       194.918 |          0.965 |               9.395 |               0.959 |              1.4   |         350.152 |       392.965 | 0.831 |

PRED-MO minus baseline (paired over common seeds; * = p < 0.05):

| baseline | KPI | change | p |
|---|---|---|---|
| FCFS | lead_time_h | -3.26 %* | 1.06e-24 |
| FCFS | on_time_rate | +1.43 %* | 5.55e-16 |
| FCFS | kwh_per_1000_good | -5.44 %* | 4.41e-42 |
| FCFS | eur_per_1000_good | -5.45 %* | 4.3e-42 |
| FCFS | press_kwh_per_kg | -11.03 %* | 4.27e-47 |
| FCFS | maintenance_h | -38.77 %* | 1.46e-71 |
| FCFS | escaped_ppm | -15.19 %* | 2.16e-68 |
| FCFS | oee | +1.33 %* | 4.77e-51 |
| SETUP+PM | lead_time_h | -2.51 %* | 1.33e-10 |
| SETUP+PM | on_time_rate | +1.50 %* | 2.33e-15 |
| SETUP+PM | kwh_per_1000_good | -4.78 %* | 3.76e-35 |
| SETUP+PM | eur_per_1000_good | -4.78 %* | 3.47e-35 |
| SETUP+PM | press_kwh_per_kg | -10.98 %* | 1.71e-46 |
| SETUP+PM | maintenance_h | -3.78 %* | 0.0126 |
| SETUP+PM | escaped_ppm | -2.81 %* | 3.12e-13 |
| SETUP+PM | oee | -0.81 %* | 1.42e-31 |
