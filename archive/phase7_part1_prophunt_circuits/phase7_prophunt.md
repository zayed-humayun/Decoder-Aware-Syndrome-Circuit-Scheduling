# Phase 7: what PropHunt's improved circuits cost the decoder

PropHunt (Viszlai, Maurya, Tannu, Martonosi, Chong; ASPLOS 2026, arXiv 2601.17580) rewrites a check circuit gate by
gate so that it fails less often. It does not look at the decoder's work. Here its own before and after
circuits, as shipped in its repository (commit 4b04cd0f42), get this project's scores.

- The circuits are read from PropHunt's saved files with an allow-list reader; none of its code is run. The gate
  layers and the memory experiment are rebuilt by `das/prophunt.py` following PropHunt's own rules (perfect start and
  end, d + 1 noisy rounds, noise on gates and measurements, none on idle qubits).
- **Connections**: size of the decoding puzzle. **BP passes**: average, BP stopped at 100; a run in which no
  detector fired needs no decoding and counts as 0 passes (on the small codes most runs are like that, so the
  average is below 1). **Work**: connections x passes, with the circuit before improvement as 1.
- **Failures per round**: with this project's trusted decoder (BP then OSD), counted PropHunt's way
  (failures / (d x runs), X and Z experiments together), 95% interval in brackets.
- **PropHunt's own figure**: the failure rate stored in its repository for the same circuit and error rate, where
  there is one. It used different decoders (matching for surface codes, BP+LSD with 30 passes for the others), so
  only rough agreement is expected; it is a check that the circuits were rebuilt correctly.
- PropHunt did not test the bivariate bicycle codes of this project, so these are its codes, not ours.

## Error rate 0.003

| Code | Circuit | Gate layers | Connections | Heaviest row | BP passes | BP stuck | Work | Failures per round | PropHunt's own figure | Runs |
|---|---|---|---|---|---|---|---|---|---|---|
| Surface code [[9,1,3]] | before | 8 | 112 | 8 | 0.69 | 0.23% | 1.00 | 4.00e-03 (3.73e-03 to 4.29e-03) | 4.47e-03 | 64,500 |
|  | after PropHunt | 11 | 126 | 9 | 0.67 | 0.22% | 1.08 | 1.22e-03 (1.09e-03 to 1.37e-03) | 1.19e-03 | 80,000 |
| Surface code [[25,1,5]] | before | 8 | 672 | 14 | 3.26 | 1.72% | 1.00 | 9.10e-04 (8.21e-04 to 1.01e-03) | 9.76e-04 | 80,000 |
|  | after PropHunt | 15 | 693 | 13 | 3.32 | 1.80% | 1.05 | 2.73e-04 (2.26e-04 to 3.29e-04) | 3.10e-04 | 80,000 |
| Surface code [[49,1,7]] | before | 9 | 1,986 | 14 | 7.64 | 5.24% | 1.00 | 2.77e-04 (2.37e-04 to 3.24e-04) | 6.21e-04 | 80,000 |
|  | after PropHunt | 20 | 2,050 | 14 | 7.38 | 4.89% | 1.00 | 1.21e-04 (9.58e-05 to 1.54e-04) | none | 80,000 |
| Surface code [[81,1,9]] | before | 8 | 4,116 | 12 | 15.03 | 12.18% | 1.00 | 1.88e-04 (1.58e-04 to 2.22e-04) | 1.95e-04 | 80,000 |
|  | after PropHunt | 13 | 4,391 | 14 | 14.05 | 11.04% | 0.99 | 5.69e-05 (4.20e-05 to 7.72e-05) | 1.97e-05 | 80,000 |
| LP code [[39,3,3]] | before | 13 | 1,656 | 33 | 8.72 | 5.51% | 1.00 | 6.77e-03 (6.33e-03 to 7.25e-03) | 1.04e-02 | 40,000 |
|  | after PropHunt | 16 | 1,660 | 32 | 9.10 | 5.80% | 1.05 | 3.89e-03 (3.64e-03 to 4.17e-03) | 7.05e-03 | 69,000 |
| RQT code [[60,2,6]] | before | 8 | 2,710 | 14 | 7.94 | 5.33% | 1.00 | 6.65e-04 (5.96e-04 to 7.41e-04) | 7.42e-04 | 80,000 |
|  | after PropHunt | 18 | 2,829 | 14 | 7.77 | 4.93% | 1.02 | 3.21e-04 (2.74e-04 to 3.76e-04) | 5.00e-04 | 80,000 |
| RQT code [[54,11,4]] | before | 16 | 3,714 | 41 | 18.12 | 12.14% | 1.00 | 1.93e-02 (1.81e-02 to 2.06e-02) | 2.76e-02 | 11,000 |
|  | after PropHunt | 40 | 3,926 | 38 | 16.21 | 9.35% | 0.95 | 1.13e-02 (1.05e-02 to 1.20e-02) | 1.87e-02 | 18,500 |
| RQT code [[108,18,4]] | before | 16 | 7,460 | 39 | 25.09 | 16.80% | 1.00 | 2.71e-02 (2.55e-02 to 2.89e-02) | 3.11e-02 | 8,000 |
|  | after PropHunt | 30 | 7,906 | 38 | 20.14 | 10.11% | 0.85 | 9.94e-03 (9.29e-03 to 1.06e-02) | 1.69e-02 | 20,500 |

## Error rate 0.001

| Code | Circuit | Gate layers | Connections | Heaviest row | BP passes | BP stuck | Work | Failures per round | PropHunt's own figure | Runs |
|---|---|---|---|---|---|---|---|---|---|---|
| Surface code [[9,1,3]] | before | 8 | 112 | 8 | 0.20 | 0.03% | 1.00 | 1.22e-03 (1.13e-03 to 1.31e-03) | 1.18e-03 | 185,500 |
|  | after PropHunt | 11 | 126 | 9 | 0.19 | 0.03% | 1.02 | 1.27e-04 (1.01e-04 to 1.59e-04) | 1.43e-04 | 200,000 |
| Surface code [[25,1,5]] | before | 8 | 672 | 14 | 0.86 | 0.19% | 1.00 | 7.90e-05 (6.34e-05 to 9.84e-05) | 8.54e-05 | 200,000 |
|  | after PropHunt | 15 | 693 | 13 | 0.87 | 0.21% | 1.05 | 9.00e-06 (4.74e-06 to 1.71e-05) | 1.15e-05 | 200,000 |
| Surface code [[49,1,7]] | before | 9 | 1,986 | 14 | 1.98 | 0.59% | 1.00 | 1.14e-05 (7.04e-06 to 1.86e-05) | 3.80e-05 | 200,000 |
|  | after PropHunt | 20 | 2,050 | 14 | 1.91 | 0.52% | 1.00 | 2.14e-06 (7.29e-07 to 6.30e-06) | none | 200,000 |
| Surface code [[81,1,9]] | before | 8 | 4,116 | 12 | 3.42 | 1.48% | 1.00 | 3.33e-06 (1.53e-06 to 7.27e-06) | 4.41e-06 | 200,000 |
|  | after PropHunt | 13 | 4,391 | 14 | 3.23 | 1.30% | 1.01 | 1.11e-06 (3.05e-07 to 4.05e-06) | 1.06e-07 | 200,000 |
| LP code [[39,3,3]] | before | 13 | 1,656 | 33 | 2.07 | 1.01% | 1.00 | 1.47e-03 (1.37e-03 to 1.58e-03) | 1.84e-03 | 167,500 |
|  | after PropHunt | 16 | 1,660 | 32 | 2.06 | 0.91% | 1.00 | 3.77e-04 (3.31e-04 to 4.29e-04) | 7.58e-04 | 200,000 |
| RQT code [[60,2,6]] | before | 8 | 2,710 | 14 | 2.11 | 0.60% | 1.00 | 3.58e-05 (2.66e-05 to 4.83e-05) | 5.26e-05 | 200,000 |
|  | after PropHunt | 18 | 2,829 | 14 | 2.08 | 0.54% | 1.02 | 7.50e-06 (3.95e-06 to 1.43e-05) | 1.96e-05 | 200,000 |
| RQT code [[54,11,4]] | before | 16 | 3,714 | 41 | 4.08 | 2.11% | 1.00 | 3.04e-03 (2.84e-03 to 3.26e-03) | 4.00e-03 | 66,000 |
|  | after PropHunt | 40 | 3,926 | 38 | 3.31 | 0.92% | 0.87 | 8.82e-04 (8.18e-04 to 9.51e-04) | 2.20e-03 | 192,500 |
| RQT code [[108,18,4]] | before | 16 | 7,460 | 39 | 6.60 | 3.57% | 1.00 | 4.47e-03 (4.18e-03 to 4.78e-03) | 4.84e-03 | 46,500 |
|  | after PropHunt | 30 | 7,906 | 38 | 4.46 | 0.86% | 0.72 | 6.73e-04 (6.18e-04 to 7.32e-04) | 1.06e-03 | 200,000 |
