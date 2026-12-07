---- MODULE Smoke ----
\* CI smoke model: a counter that flips between 0 and 1. It proves that Java, tla2tools.jar and TLC
\* work in the fv job before a real model (sync lock and recovery) lands. It models no code.
EXTENDS Naturals

VARIABLE n

Init == n = 0
Next == n' = 1 - n
Spec == Init /\ [][Next]_n

TypeOK == n \in {0, 1}
====
