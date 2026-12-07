------------------------------ MODULE SyncLock ------------------------------
(***************************************************************************)
(* Sync job lock and recovery protocol of backend/app/sync/runner.py.       *)
(*                                                                          *)
(* One job per worker; every worker syncs the same index. Workers          *)
(* (run_job) and one recovery pass (recover_stale_jobs) interleave at the  *)
(* granularity of database statements. The index lock is a PostgreSQL      *)
(* session-level advisory lock.                                             *)
(*                                                                          *)
(* Protocol = "current": the code as it is. Recovery decides "no live      *)
(* worker" by taking the lock itself (IndexLock.is_held acquires and       *)
(* releases it), then fails the job with an unconditional UPDATE.          *)
(* Protocol = "fixed": the repair designed for #53. Recovery only reads    *)
(* the lock (pg_locks), the UPDATE is conditional on the status it read    *)
(* (compare-and-set), and a worker re-reads its job status after it        *)
(* acquired the lock and gives up when the job is no longer pending.       *)
(*                                                                          *)
(* Not modelled: tickers, cancel, the 5 minute pending grace (recovery may *)
(* load a pending job at any time, which is the case after the grace),     *)
(* more than one recovery pass.                                             *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Workers, Protocol

ASSUME Protocol \in {"current", "fixed"}

Active == {"pending", "in_progress"}
Holding == {"locked", "running", "finished"}

VARIABLES
    jobStatus,     \* [Workers -> status] status of the job of each worker
    lock,          \* "free", "probe" (taken by recovery) or the worker holding it
    wpc,           \* [Workers -> worker program counter]
    rpc,           \* recovery program counter
    rtarget,       \* job recovery loaded (a worker name, or "none")
    rseen,         \* status of that job when recovery loaded it
    spuriousBusy,  \* history: a worker was refused the lock because of recovery's probe
    lostTerminal   \* history: recovery overwrote a completed job

vars == <<jobStatus, lock, wpc, rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

TypeOK ==
    /\ jobStatus \in [Workers -> {"none", "pending", "in_progress", "completed", "failed"}]
    /\ lock \in Workers \cup {"free", "probe"}
    /\ wpc \in [Workers -> {"idle", "read", "locked", "running", "finished", "done", "crashed"}]
    /\ rpc \in {"idle", "loaded", "probed", "decided", "done"}
    /\ rtarget \in Workers \cup {"none"}
    /\ rseen \in {"none", "pending", "in_progress"}
    /\ spuriousBusy \in BOOLEAN
    /\ lostTerminal \in BOOLEAN

Init ==
    /\ jobStatus = [w \in Workers |-> "none"]
    /\ lock = "free"
    /\ wpc = [w \in Workers |-> "idle"]
    /\ rpc = "idle"
    /\ rtarget = "none"
    /\ rseen = "none"
    /\ spuriousBusy = FALSE
    /\ lostTerminal = FALSE

\* The API (POST /sync/start) or the CLI creates a pending job.
Create(w) ==
    /\ jobStatus[w] = "none"
    /\ jobStatus' = [jobStatus EXCEPT ![w] = "pending"]
    /\ UNCHANGED <<lock, wpc, rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* run_job loads its job and checks that it is pending.
Read(w) ==
    /\ wpc[w] = "idle"
    /\ jobStatus[w] = "pending"
    /\ wpc' = [wpc EXCEPT ![w] = "read"]
    /\ UNCHANGED <<jobStatus, lock, rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* IndexLock.acquire (pg_try_advisory_lock). A refused worker fails its own job (EXIT_BUSY).
Acquire(w) ==
    /\ wpc[w] = "read"
    /\ IF lock = "free"
       THEN /\ lock' = w
            /\ wpc' = [wpc EXCEPT ![w] = "locked"]
            /\ UNCHANGED <<jobStatus, spuriousBusy>>
       ELSE /\ jobStatus' = [jobStatus EXCEPT ![w] = "failed"]
            /\ wpc' = [wpc EXCEPT ![w] = "done"]
            /\ spuriousBusy' = (spuriousBusy \/ lock = "probe")
            /\ UNCHANGED lock
    /\ UNCHANGED <<rpc, rtarget, rseen, lostTerminal>>

\* With the lock held: fail the other active jobs of the index (superseded), start this one.
\* "fixed": first re-read the job; if recovery failed it meanwhile, release and stop.
Begin(w) ==
    /\ wpc[w] = "locked"
    /\ IF Protocol = "fixed" /\ jobStatus[w] # "pending"
       THEN /\ lock' = "free"
            /\ wpc' = [wpc EXCEPT ![w] = "done"]
            /\ UNCHANGED jobStatus
       ELSE /\ jobStatus' = [o \in Workers |->
                    IF o = w THEN "in_progress"
                    ELSE IF jobStatus[o] \in Active THEN "failed"
                    ELSE jobStatus[o]]
            /\ wpc' = [wpc EXCEPT ![w] = "running"]
            /\ UNCHANGED lock
    /\ UNCHANGED <<rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* All tickers synced: the job is committed as completed, then the lock is released (finally).
Finish(w) ==
    /\ wpc[w] = "running"
    /\ jobStatus' = [jobStatus EXCEPT ![w] = "completed"]
    /\ wpc' = [wpc EXCEPT ![w] = "finished"]
    /\ UNCHANGED <<lock, rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

Release(w) ==
    /\ wpc[w] = "finished"
    /\ lock' = "free"
    /\ wpc' = [wpc EXCEPT ![w] = "done"]
    /\ UNCHANGED <<jobStatus, rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* The worker process dies: PostgreSQL drops its session, so its lock disappears.
Crash(w) ==
    /\ wpc[w] \in Holding
    /\ wpc' = [wpc EXCEPT ![w] = "crashed"]
    /\ lock' = IF lock = w THEN "free" ELSE lock
    /\ UNCHANGED <<jobStatus, rpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* recover_stale_jobs loads the active jobs.
RLoad(t) ==
    /\ rpc = "idle"
    /\ jobStatus[t] \in Active
    /\ rtarget' = t
    /\ rseen' = jobStatus[t]
    /\ rpc' = "loaded"
    /\ UNCHANGED <<jobStatus, lock, wpc, spuriousBusy, lostTerminal>>

\* IndexLock.is_held: "current" takes the lock to see whether it is free; "fixed" only looks.
RProbe ==
    /\ rpc = "loaded"
    /\ IF lock = "free"
       THEN /\ rpc' = "probed"
            /\ lock' = (IF Protocol = "current" THEN "probe" ELSE lock)
       ELSE /\ rpc' = "done"
            /\ UNCHANGED lock
    /\ UNCHANGED <<jobStatus, wpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* "current" releases the probe lock right away; the job is failed afterwards.
RDecide ==
    /\ rpc = "probed"
    /\ rpc' = "decided"
    /\ lock' = IF Protocol = "current" THEN "free" ELSE lock
    /\ UNCHANGED <<jobStatus, wpc, rtarget, rseen, spuriousBusy, lostTerminal>>

\* db.commit(): "current" writes status = failed whatever the row holds now;
\* "fixed" writes it only when the row still has the status that was read.
RCommit ==
    /\ rpc = "decided"
    /\ rpc' = "done"
    /\ IF Protocol = "current"
       THEN /\ jobStatus' = [jobStatus EXCEPT ![rtarget] = "failed"]
            /\ lostTerminal' = (lostTerminal \/ jobStatus[rtarget] = "completed")
       ELSE /\ jobStatus' = IF jobStatus[rtarget] = rseen
                            THEN [jobStatus EXCEPT ![rtarget] = "failed"]
                            ELSE jobStatus
            /\ UNCHANGED lostTerminal
    /\ UNCHANGED <<lock, wpc, rtarget, rseen, spuriousBusy>>

RSkip == \* the lock is held: a live worker runs the job
    /\ rpc = "loaded"
    /\ lock # "free"
    /\ rpc' = "done"
    /\ UNCHANGED <<jobStatus, lock, wpc, rtarget, rseen, spuriousBusy, lostTerminal>>

Next ==
    \/ \E w \in Workers : Create(w) \/ Read(w) \/ Acquire(w) \/ Begin(w)
                          \/ Finish(w) \/ Release(w) \/ Crash(w)
    \/ \E t \in Workers : RLoad(t)
    \/ RProbe \/ RSkip \/ RDecide \/ RCommit

Spec == Init /\ [][Next]_vars

(* Laws *)

\* One writer per index: at most one worker holds the lock.
MutualExclusion == Cardinality({w \in Workers : wpc[w] \in Holding}) <= 1

\* A worker that is syncing its job sees that job as in progress; recovery never fails it.
RunningJobIsInProgress == \A w \in Workers : wpc[w] = "running" => jobStatus[w] = "in_progress"

\* A worker is never refused the lock because recovery is probing it.
NoSpuriousBusy == ~spuriousBusy

\* A completed job is never turned into a failed one.
TerminalStable == ~lostTerminal

===============================================================================
