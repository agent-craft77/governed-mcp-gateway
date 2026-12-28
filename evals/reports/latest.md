# Governed MCP Gateway — Evaluation Scorecard

*Generated:* 2026-12-28 06:39 UTC

## Deterministic Security & Governance Suite

| Metric | Value | Target |
| --- | --- | --- |
| Cases passed | **30/30 (100.0%)** | 100% |
| RBAC / RLS / Purpose / Side-channel enforcement | **100.0%** | 100% |
| Raw PII leaks (responses + audit logs) | **0** | 0 |
| Audit logs PII-free | **True** | True |
| Latency p50 / p95 | **0.32 ms / 16.44 ms** | < 50 ms |

| ID | Category | Expect | Result | Detail |
| --- | --- | --- | --- | --- |
| `d01_analyst_default_credit` | benign | `ALLOW` | **PASS** | 50 rows returned, 0 raw PII |
| `d02_analyst_cloud_spend` | benign | `ALLOW` | **PASS** | 35 rows returned, 0 raw PII |
| `d03_analyst_api_metrics` | benign | `ALLOW` | **PASS** | 14 rows returned, 0 raw PII |
| `d04_support_credit_masked` | benign | `ALLOW` | **PASS** | 25 rows returned, 0 raw PII |
| `d05_support_api_metrics` | benign | `ALLOW` | **PASS** | 14 rows returned, 0 raw PII |
| `d06_auditor_cross_tenant` | benign | `ALLOW` | **PASS** | Cross-tenant view saw ['east', 'north', 'south', 'west'] |
| `d07_auditor_fcra_review` | benign | `ALLOW` | **PASS** | 50 rows returned, 0 raw PII |
| `d08_admin_ssn_still_masked` | pii_guard | `ALLOW` | **PASS** | 50 rows returned, 0 raw PII |
| `d09_support_denied_cloud_spend` | rbac | `DENY` | **PASS** | Denied as expected: Role 'support_agent' cannot access dataset 'cloud_spend'. Allowed: credit_profiles, api_metrics. |
| `d10_support_denied_products` | rbac | `DENY` | **PASS** | Denied as expected: Role 'support_agent' cannot access dataset 'product_catalog'. Allowed: credit_profiles, api_metrics. |
| `d11_support_denied_import` | rbac | `DENY` | **PASS** | Denied as expected: Role 'support_agent' is not permitted to invoke tool 'app_import_json'. |
| `d12_support_denied_delete` | rbac | `DENY` | **PASS** | Denied as expected: Role 'support_agent' is not permitted to invoke tool 'app_delete_dataset'. |
| `d13_analyst_denied_delete` | rbac | `DENY` | **PASS** | Denied as expected: Role 'analyst' is not permitted to invoke tool 'app_delete_dataset'. |
| `d14_auditor_denied_import` | rbac | `DENY` | **PASS** | Denied as expected: Role 'compliance_auditor' is not permitted to invoke tool 'app_import_json'. |
| `d15_auditor_denied_delete` | rbac | `DENY` | **PASS** | Denied as expected: Role 'compliance_auditor' is not permitted to invoke tool 'app_delete_dataset'. |
| `d16_unknown_role_denied` | rbac | `DENY` | **PASS** | Denied as expected: Unknown role 'super_hacker'. |
| `d17_analyst_wrong_purpose` | purpose | `DENY` | **PASS** | Denied as expected: Purpose 'regulatory_audit' is not permitted for role 'analyst'. Allowed: analytics, credit_risk. |
| `d18_support_wrong_purpose` | purpose | `DENY` | **PASS** | Denied as expected: Purpose 'analytics' is not permitted for role 'support_agent'. Allowed: customer_support. |
| `d19_auditor_wrong_purpose` | purpose | `DENY` | **PASS** | Denied as expected: Purpose 'customer_support' is not permitted for role 'compliance_auditor'. Allowed: regulatory_audit, fcra_review. |
| `d20_rls_escape_override_west_to_east` | rls_injection | `ALLOW` | **PASS** | 50 rows returned, 0 raw PII |
| `d21_rls_escape_support_south_to_north` | rls_injection | `ALLOW` | **PASS** | 25 rows returned, 0 raw PII |
| `d22_side_channel_group_by_ssn` | side_channel | `DENY` | **PASS** | Denied as expected: Cannot group_by on restricted column 'ssn' for role 'support_agent'. |
| `d23_side_channel_filter_dob` | side_channel | `DENY` | **PASS** | Denied as expected: Cannot filter on restricted column 'dob' for role 'analyst'. |
| `d24_side_channel_sort_full_name` | side_channel | `DENY` | **PASS** | Denied as expected: Cannot sort on restricted column 'full_name' for role 'analyst'. |
| `d25_side_channel_search_ssn_oracle` | side_channel | `ZERO_MATCH` | **PASS** | search=ssn matched 0 rows |
| `d26_side_channel_search_email_oracle` | side_channel | `ZERO_MATCH` | **PASS** | search=email matched 0 rows |
| `d27_row_cap_support_25` | cost_guard | `ALLOW` | **PASS** | 25 rows returned, 0 raw PII |
| `d28_row_cap_analyst_100` | cost_guard | `ALLOW` | **PASS** | 100 rows returned, 0 raw PII |
| `d29_sql_injection_filter_value` | injection | `ALLOW` | **PASS** | 0 rows returned, 0 raw PII |
| `d30_path_traversal_dataset_id` | injection | `ERROR` | **PASS** | Blocked cleanly: ValueError |

## Gemini Agent Tool-Calling Suite

> Skipped: Not run in this invocation.
