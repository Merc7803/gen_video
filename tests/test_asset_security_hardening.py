from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_node(source: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "--input-type=module", "--eval", source],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


class AssetSecurityHardeningTests(unittest.TestCase):
    def test_pricing_uses_model_table_and_override(self) -> None:
        result = run_node(
            """
            import {resolveAssetPricing} from './scripts/lib/asset-pricing.mjs';
            const table = resolveAssetPricing({
              provider: 'fixture',
              imageModel: 'fixture-model',
              visionProvider: 'fixture',
              visionModel: 'fixture-vision-model',
              budgetUsd: 1,
            });
            const override = resolveAssetPricing({
              provider: 'unknown',
              imageModel: 'unknown',
              visionProvider: 'unknown',
              visionModel: 'unknown',
              budgetUsd: 1,
              imageOverrideUsd: 0.25,
              visionOverrideUsd: 0.05,
            });
            console.log(JSON.stringify({table, override}));
            """
        )

        self.assertEqual(0, result.returncode, result.stderr)
        payload = json.loads(result.stdout)
        self.assertGreater(payload["table"]["imageEstimatedCostUsd"], 0)
        self.assertEqual("model_table", payload["table"]["imagePricingSource"])
        self.assertEqual(0.25, payload["override"]["imageEstimatedCostUsd"])
        self.assertEqual("override", payload["override"]["imagePricingSource"])

    def test_pricing_fails_fast_for_unknown_model_when_budget_enabled(self) -> None:
        result = run_node(
            """
            import {resolveAssetPricing} from './scripts/lib/asset-pricing.mjs';
            resolveAssetPricing({
              provider: 'unknown',
              imageModel: 'unknown',
              visionProvider: 'unknown',
              visionModel: 'unknown',
              budgetUsd: 1,
            });
            """
        )

        self.assertNotEqual(0, result.returncode)
        self.assertIn("price", result.stderr.lower())

    def test_timeout_is_retryable(self) -> None:
        result = run_node(
            """
            import {fetchWithTimeout} from './scripts/lib/fetch-with-timeout.mjs';
            const never = (_url, {signal}) => new Promise((_resolve, reject) => {
              signal.addEventListener('abort', () => reject(signal.reason));
            });
            try {
              await fetchWithTimeout('https://example.test', {}, {
                timeoutMs: 10,
                fetchImpl: never,
                operation: 'test request',
              });
            } catch (error) {
              console.log(JSON.stringify({retryable: error.retryable, code: error.code}));
            }
            """
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(
            {"retryable": True, "code": "request_timeout"},
            json.loads(result.stdout),
        )

    def test_network_failure_is_retryable(self) -> None:
        result = run_node(
            """
            import {fetchWithTimeout} from './scripts/lib/fetch-with-timeout.mjs';
            try {
              await fetchWithTimeout('https://example.test', {}, {
                timeoutMs: 100,
                fetchImpl: async () => { throw new TypeError('network unavailable'); },
                operation: 'test request',
              });
            } catch (error) {
              console.log(JSON.stringify({retryable: error.retryable, code: error.code}));
            }
            """
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(
            {"retryable": True, "code": "network_error"},
            json.loads(result.stdout),
        )

    def test_response_body_limit_is_retryable_before_json_parse(self) -> None:
        result = run_node(
            """
            import {readResponseTextWithLimit} from './scripts/lib/fetch-with-timeout.mjs';
            const response = {
              headers: new Map([['content-length', '10']]),
              async text() { throw new Error('text should not be read'); },
            };
            try {
              await readResponseTextWithLimit(response, {
                limitBytes: 5,
                operation: 'limited response',
              });
            } catch (error) {
              console.log(JSON.stringify({retryable: error.retryable, code: error.code}));
            }
            """
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(
            {"retryable": True, "code": "response_too_large"},
            json.loads(result.stdout),
        )

    def test_base64_size_limit_rejects_before_decode(self) -> None:
        result = run_node(
            """
            import {decodeBase64AssetWithLimit} from './scripts/lib/asset-decoder.mjs';
            try {
              decodeBase64AssetWithLimit('A'.repeat(16), {limitBytes: 5});
            } catch (error) {
              console.log(JSON.stringify({retryable: error.retryable, code: error.code}));
            }
            """
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(
            {"retryable": True, "code": "base64_asset_too_large"},
            json.loads(result.stdout),
        )

    def test_oversized_asset_is_rejected_before_decode(self) -> None:
        result = run_node(
            """
            import {decodeAndValidateAsset} from './scripts/lib/asset-decoder.mjs';
            const result = await decodeAndValidateAsset(Buffer.alloc(20 * 1024 * 1024 + 1), 'png');
            console.log(JSON.stringify(result));
            """
        )

        self.assertEqual(0, result.returncode, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertIsNone(payload["metadata"])
        self.assertEqual(["file_size_limit_exceeded"], payload["errors"])


if __name__ == "__main__":
    unittest.main()
