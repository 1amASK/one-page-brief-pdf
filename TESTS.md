# Writing Tests

This is an original summary of the test-writing guide adopted for new or modified tests. The source text is not copied here because its license is unclear.

Every new or modified test should check meaningful behavior, an invariant, or an explicit contract. A useful test fails when a realistic bug is present, and it does not fail merely because configuration, reference data, wording, markup, or internal structure changed while behavior stayed correct.

- Exercise the real application code and assert observable results: returned data, stored state, side effects, access checks, or errors.
- Prefer known inputs and independently known results. Do not reimplement the application's formula inside the test.
- Cover boundaries and failure paths, including limits and rejected access.
- Keep tests deterministic and independent of order.
- Assertions about markup, CSS, presentation, or literal user-facing text are appropriate only when that detail is itself a contract, such as an API schema, an accessibility requirement, or a public interface.
- Do not remove or weaken an existing test just because it fails. Existing tests stay; this guide applies to new or modified tests.
