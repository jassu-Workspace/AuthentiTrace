# V2 checkpoint fine-tuning

- [x] Test parent selection, data integrity, focused training, calibration and ONNX parity.
- [x] Verify V1 weights and the original four splits. Reset training state. Target two epochs on both T4s.
- [x] Retain V1 as a validation candidate. Separate model selection, calibration, threshold setting and reporting.
- [x] Build the standalone notebook and document the comparison, runtime limits and release gates.

Local CPU fixtures verified transfer and fallback. Actual V2 T4 measurements remain outstanding.
