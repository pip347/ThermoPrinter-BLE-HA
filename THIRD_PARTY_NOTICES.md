# Third-party notices

## Thermal Sans Mono

The integration bundles glyph matrices derived from
[Thermal Sans Mono v0.2](https://github.com/mike42/thermal-sans-mono).

The original font is derived from GNU Unifont and is licensed under the GNU General
Public License version 2 or later, with the GNU Font Embedding Exception:

```text
Copyright (C) 2018 Michael Billington
Derived from Unifont:
Copyright (C) 1998-2017 Roman Czyborra, Paul Hardy, Qianqian Fang,
Andrew Miller, Johnnie Weaver, David Corbett, et al.
```

The complete upstream license is included in
[LICENSE_THERMAL_SANS_MONO.txt](LICENSE_THERMAL_SANS_MONO.txt). The original 12x24
and 9x17 BDF source files bundled with this integration are in
`custom_components/thermo_printer_ble/fonts/`.

The BDF glyphs have been adapted into project-native raster matrices for the printer:

- Title: upstream 12x24 source, 12-dot advance
- Body: upstream 12x24 glyph source statically adapted to a 9x17 matrix, 9-dot advance
