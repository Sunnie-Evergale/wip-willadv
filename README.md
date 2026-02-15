# WIP Image Format Tool

A VN tool for decoding, encoding, splitting, and merging WIP (Will Co. proprietary image format) files. 
Developed by Sunnie Evergale.

## Features

- **Decode WIP to TGA** - Extract images as TGA files with metadata INI
- **Encode TGA to WIP** - Rebuild WIP files from edited TGAs
- **Split multi-frame WIP** - Separate into individual frame files
- **Merge single-frame WIPs** - Combine back into multi-frame file
- **Incremental encoding** - Only recompress changed frames (fast)
- **Lazy matching** - Better compression (~1% smaller, slower)
- **Auto-detection** - Tool figures out what to do based on file types

## Usage

```bash
# Auto-decode (creates folder based on filename)
python3 wip_tool.py maingp.wip                    # -> maingp/

# Decode to specific folder
python3 wip_tool.py maingp.wip output_folder/

# Encode folder back to WIP
python3 wip_tool.py output_folder/ maingp.wip

# Encode with options
python3 wip_tool.py output_folder/ maingp.wip --lazy    # Better compression
python3 wip_tool.py output_folder/ maingp.wip --inc     # Incremental (only changed files)

# Show WIP info
python3 wip_tool.py info maingp.wip
```

## Incremental Mode (Recommended)

**IMPORTANT: Always use `--inc` for encoding to ensure game compatibility.**

The tool's LZSS compression produces slightly larger files than the original encoder, which can cause some games to crash. Incremental mode solves this by reusing the original compressed data for unchanged frames.

**Workflow:**

```bash
# 1. Decode WIP to folder
python3 wip_tool.py maingp.wip maingp_decoded/

# 2. Copy original WIP into the folder (required for incremental mode)
cp maingp.wip maingp_decoded/

# 3. Edit TGAs as needed...

# 4. Re-encode with --inc (only edited frames are recompressed)
python3 wip_tool.py maingp_decoded/ maingp_new.wip --inc
```

**How it works:**
1. Reads stored hash from INI
2. Computes hash of current TGA
3. If unchanged, reuses original compressed data from the WIP in the folder
4. Only recompresses frames that were actually edited

**Result:** Unchanged frames keep their original (game-compatible) compression.

## Multi-Frame Support

WIP files can contain multiple frames. The tool handles both single and multi-frame files:

- **Decode**: Creates `basename_0.tga`, `basename_1.tga`, etc. + `basename.ini`
- **Encode**: Reads all numbered TGAs and combines with INI metadata
- **Split**: Multi-frame WIP → individual single-frame WIPs
- **Merge**: Multiple single-frame WIPs → one multi-frame WIP

## Output Format

### TGA Files
- 24-bit BGR format
- Bottom-to-top storage (standard TGA)

### INI File
```ini
[WIPF]
ImgCount = 13
BitDepth = 24

[WIPF_0]
Width = 800
Height = 600
X = 0
Y = 0
Unknown = 0
Hash = 78f0cef2e9e744ad20b048a7ae1c05e6  ; For incremental mode

[WIPF_1]
...
```

## Compression

The tool implements LZSS compression compatible with the WIP format:

- Original WIP: 472,878 bytes
- Re-encoded (without --inc): ~509,000 bytes (+7.7%)

**Note:** Re-encoded files without `--inc` may not work in some games due to larger frame sizes. Always use incremental mode for game-compatible output.

## Requirements

- Python 3.6+
- No external dependencies

## GUI Version

A graphical interface is also available:

```bash
python3 wip_gui.py
```

Features:
- File and folder selection
- Operation selection (Decode/Encode/Split/Merge/Info)
- Incremental mode checkbox (enabled by default)
- Progress bar and log output

## File Structure

```
ssimg-proj/
├── wip_tool.py       # Command-line tool
├── wip_gui.py        # GUI version
├── README.md         # This file
└── WIP_FORMAT.md     # Technical format documentation
```

## License

MIT License

## Acknowledgments

- **morkt** - C# reference implementation (ImageWIP.cs, ArcWIP.cs) from the GameRes framework, used to understand the WIP format and LZSS compression algorithm. MIT License.
- **RxAdvHD** - C++ reference implementation (WIP.h, LZSS.h) from AdvHDTools, used to understand the WIP format structure.
- **Adrianrhod** - For always helping me with my questions
