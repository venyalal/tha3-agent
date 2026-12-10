"""The Planner and Analyst prompts state the facts the code checks them against."""

import json
import sqlite3

from src import analyst, llm, planner
from src.tools.database import SCHEMA
from src.tools.simulator import DEFAULT_DB_PATH


class Capture:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate(self, prompt, tag):
        self.prompts.append(prompt)
        return self.reply


def test_schema_matches_the_database():
    with sqlite3.connect(DEFAULT_DB_PATH) as db:
        for table in ("products", "retailers", "sales"):
            columns = [row[1] for row in db.execute(f"pragma table_info({table})")]
            assert f"{table}({', '.join(columns)})" in SCHEMA


def test_planner_prompt_states_owners_and_tables():
    model = Capture({"decision": "stop", "reason": "x"})
    llm.configure(model)
    planner.decide({}, [])
    assert json.dumps(planner.OWNERS) in model.prompts[0] and SCHEMA in model.prompts[0]


def test_analyst_prompt_states_tables():
    model = Capture({"tool": "need_info", "arguments": {}, "reason": "x"})
    llm.configure(model)
    analyst.choose_tool({})
    assert SCHEMA in model.prompts[0]
