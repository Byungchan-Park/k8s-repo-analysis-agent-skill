# Superseded D15 attempt

Do not aggregate this matrix. The evaluator ground truth incorrectly treated
the repository's optional MySQL/PostgreSQL profiles as required external
dependencies. A fresh matrix uses the independently evidenced default H2
runtime: no required external dependency, with those optional databases still
explicitly forbidden as application workloads.
