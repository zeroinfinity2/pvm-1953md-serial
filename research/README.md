# Research archive

The source is the operator-supplied `pvm-test.zip`. The public archive carries 28 JSON captures and 20 source experiment scripts. Where present, the serial device identifier was replaced with `<redacted-serial-port>`. Filenames, observation text, packet bytes, timestamps and experiment outcomes were preserved. Files without device paths are byte-for-byte copies. The original ZIP was preserved separately. Its virtual environment, Python caches and operating system metadata were excluded.

The [manifest](manifest.json) records the original and shipped SHA-256 hashes and the number of device path substitutions in each file. The [evidence index](evidence-index.md) connects claims to their experiments and identifies limitations.

The captures record actual bench experiments, including inconclusive and failed runs. Prompts, predictions, comments and exploratory command names in the scripts are historical material. Several scripts include writes and assumptions that were subsequently superseded. Review a script and supply an appropriate serial port before considering any run. The library and test suite never execute these scripts.

The original project code and authored documentation are covered by the top-level MIT license. Supplied research captures and scripts retain their original provenance and rights. The project distributes sanitized copies as supplied for preservation, with no additional license grant asserted for that source material. Linked Sony documentation retains its own copyright.
