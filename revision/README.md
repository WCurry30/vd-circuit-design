# Implementation notes

The shared evaluator in `development/` reads device models and structural specifications from `benchmark/`. The new-topology study uses the original R14 task definitions, methods and evaluator in all three runs. The main comparison includes the R19 alias handling and R21 planning and adapter normalization changes. R22 evaluates an additional set of parameterized cells separately.

The versioned directories document the original experiment logic. Live runners and historical migration scripts depend on the experiment host, private runtime environment, encoder weights, KiCad, Bubblewrap and intermediate archives. The public snapshot omits runtime caches, account information and machine-specific paths. Use the offline commands in the repository README for the distributed records. The source archive and its historical scripts are not a portable live execution environment.
