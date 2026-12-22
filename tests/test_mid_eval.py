# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""The mid-size eval tasks stay valid: the bug is there, and the task can be solved."""

import unittest

from magent.evals.edit_repair.mid.materialize import MID_ROOT, base_available
from magent.evals.edit_repair.runner import list_fixtures, run_plumbing


class MidEvalTests(unittest.TestCase):
    @unittest.skipUnless(base_available(), "pinned commit not in this clone")
    def test_one_task_end_to_end(self) -> None:
        row = run_plumbing(MID_ROOT / "bug_env_local_editable")
        self.assertTrue(row.check_passes_on_broken_fixture, row.check_output)
        self.assertTrue(row.must_still_pass_on_broken, row.guard_output)

    def test_every_task_is_complete(self) -> None:
        tasks = list_fixtures([MID_ROOT])
        self.assertEqual(len(tasks), 8)
        for task in tasks:
            self.assertTrue((task / "check.py").is_file() and (task / "base.json").is_file(), task.name)


if __name__ == "__main__":
    unittest.main()
