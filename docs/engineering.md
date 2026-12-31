# Engineering guide

## Flow

Suite JSON → case validation → mock or Linux adapter → typed predicates and retries → reports. An isolated Linux probe process enforces per-attempt timeouts. The adapter can only run predefined read-only observations. Mock BMC, Redfish and drive health consume local fixture values.

## Requirement traceability

| Requirement | Evidence |
|---|---|
| CPU, DRAM and PCIe detection | TC-001–006 |
| Storage and local link | TC-007–011 |
| Firmware, temperature, and fan | TC-012–015 |
| Boot, kernel, architecture and management-plane evidence | TC-016–021 |
| Retry evidence and selective re-run | tests/test_framework.py · mock report TC-014 |
| Missing data and interruption evidence | tests/test_framework.py · mock report TC-015 |
| Machine-readable CI evidence | reports/demo/junit.xml |

## Verification plan

Assert the case schema, type checks and selection. Exercise PASS, FAIL, ERROR, SKIP and UNKNOWN. Reproduce timeout, interruption and retry paths. Run the whole simulated suite, then run selected local Linux inventory probes and record the distinction.
