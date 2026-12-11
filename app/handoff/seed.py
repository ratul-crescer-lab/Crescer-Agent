"""First-start sample content. Everything here is synthetic and labelled SAMPLE."""
import shutil

from . import bots, catalog, core, indexes, ingest, people as pp

C = {"id": "bootstrap", "name": "setup", "tier": "c-suite"}
SAMPLE_RECORDS = [
    dict(title="[SAMPLE] LAS ground classification test", type="experiment", location={"kind": "server", "host": "Bali", "path": "/SAMPLE/experiments/las_ground_class_01"},
         owner="ratul", topics=["las-files"], summary="Ground-point classification on a LAS tile set; results table and plots in the folder.", access="staff", related=[]),
    dict(title="[SAMPLE] LAS tile set, survey A", type="dataset", location={"kind": "server", "host": "Ninja", "path": "/SAMPLE/data/las/survey_a"},
         owner="sachin", topics=["las-files", "infrastructure"], summary="Raw and cleaned LAS tiles used by the classification tests.", access="staff"),
    dict(title="[SAMPLE] LAS processing notes", type="doc", location={"kind": "gdrive", "host": None, "path": "SAMPLE / Engineering / LAS processing notes"},
         owner="pratyaksh", topics=["las-files"], summary="Working notes on how LAS files are filtered and exported.", access="staff"),
    dict(title="[SAMPLE] Q4 compensation bands", type="doc", location={"kind": "gdrive", "host": None, "path": "SAMPLE / Leadership / Compensation bands"},
         owner="geoff", topics=["people-and-hiring"], summary="Draft compensation bands for the analyst role.", access="exec-only"),
    dict(title="[SAMPLE] GPU purchase quote", type="doc", location={"kind": "gdrive", "host": None, "path": "SAMPLE / Ops / GPU purchase quote"},
         owner="hemanth", topics=["infrastructure"], summary="Vendor quote for the Ninja GPU purchase.", access="leads"),
]


def run():
    """First start. The founding roster and the default bots always. Sample notes and records only when asked for
    (HANDOFF_SEED_SAMPLES=1 or "seed_samples": true), so a real folder never fills with samples."""
    pp.bootstrap()
    bots.seed()
    if core.seed_samples():
        inbox = core.vault() / "inbox"
        for f in sorted((core.APP / "sample-notes").glob("*")):
            if not (inbox / f.name).exists():
                shutil.copy(f, inbox / f.name)
    ingest.run_once()  # idempotent: notes already read are skipped
    if core.seed_samples() and not catalog._cards():
        made = [catalog.add_record(C, r) for r in SAMPLE_RECORDS]
        # link the first record to the dataset and the doc, as an example of "related"
        catalog.update_record(C, made[0]["id"], {"related": [made[1]["id"], made[2]["id"]]})
    indexes.rebuild_all()
