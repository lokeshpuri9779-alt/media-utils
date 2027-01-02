import unittest

from astra_v2.wan_cpu_shadow import (
    assess_wan_cpu_shadow, dit_flops, estimate_runtime_s, latent_tokens)


class WanCpuShadowTests(unittest.TestCase):
    def test_latent_tokens_production_shape(self):
        # 81f -> 21 latent, 480/16=30, 832/16=52
        self.assertEqual(latent_tokens(81, 832, 480), 21 * 30 * 52)

    def test_cfg_doubles_flops(self):
        base = dit_flops(17, 448, 256, 10, False)
        self.assertEqual(dit_flops(17, 448, 256, 10, True), 2 * base)

    def test_unmeasured_throughput_fails_closed(self):
        self.assertIsNone(estimate_runtime_s(1e12, None))
        r = assess_wan_cpu_shadow(ram_gb=16, disk_free_gb=100)
        self.assertEqual(r["verdict"], "measure_first")
        self.assertFalse(r["tiers"]["micro_probe"]["within_budget"])

    def test_procedural_primary_and_never_publisher_eligible(self):
        r = assess_wan_cpu_shadow(measured_cpu_gflops=10000,
                                  ram_gb=64, disk_free_gb=500)
        self.assertEqual(r["primary_engine"], "procedural")
        self.assertTrue(r["shadow_only"])
        self.assertFalse(r["publisher_eligible"])
        self.assertFalse(r["promotion_ready"])

    def test_slow_cpu_infeasible_even_for_micro_probe(self):
        # 3.5 GFLOPS measured on the Muse VM 2027-01-02.
        r = assess_wan_cpu_shadow(measured_cpu_gflops=3.5,
                                  ram_gb=16, disk_free_gb=100)
        self.assertEqual(r["verdict"], "infeasible_on_this_cpu")
        self.assertGreater(
            r["tiers"]["production_clip"]["estimated_runtime_min"],
            10000)

    def test_runner_class_cpu_micro_probe_only(self):
        r = assess_wan_cpu_shadow(measured_cpu_gflops=100,
                                  ram_gb=16, disk_free_gb=100)
        self.assertTrue(r["tiers"]["micro_probe"]["within_budget"])
        self.assertFalse(r["tiers"]["production_clip"]["within_budget"])
        self.assertIn(r["verdict"], ("micro_probe_only",
                                     "small_probe_only"))

    def test_paid_or_small_ram_or_disk_blocked(self):
        r = assess_wan_cpu_shadow(measured_cpu_gflops=100, ram_gb=8,
                                  disk_free_gb=10, cost_inr=1)
        self.assertEqual(r["verdict"], "blocked")
        self.assertIn("cost_not_zero_inr", r["blockers"])
        self.assertTrue(any(b.startswith("ram_") for b in r["blockers"]))
        self.assertTrue(any(b.startswith("disk_") for b in r["blockers"]))

    def test_wall_budget_cannot_exceed_runner_limit(self):
        r = assess_wan_cpu_shadow(measured_cpu_gflops=100, ram_gb=16,
                                  disk_free_gb=100, max_wall_min=9999)
        self.assertIn("wall_budget_exceeds_runner_job_limit",
                      r["blockers"])


if __name__ == "__main__":
    unittest.main()
