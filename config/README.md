# Template configuration

This directory is for reviewed schemas and public pack metadata. Real source
catalogs, import recipes, generated `pack.json` files and extracted graphics stay
under ignored `local/`: their locators and fingerprints identify one installation.

The initial importer formats are documented in [SH1:DE import](../docs/SH1DE_IMPORT.md).
They are data, with no executable callbacks. Source names/Unity path IDs identify
an audited source build; public logical asset IDs are chosen separately. Relative
paths must remain inside the configured pack root. A graphics pack does not by
itself establish a complete or compatible in-game landscape.
