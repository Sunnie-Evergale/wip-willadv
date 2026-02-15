# WIP Image Format Documentation

This document describes the WIP (Will Co. proprietary image format) based on analysis of the C# source code (ImageWIP.cs, ArcWIP.cs) and reverse engineering of sample files.

## Overview

WIP is a compressed image format used by Will Co. games. It supports both 24-bit color (planar RGB) and 8-bit indexed color modes.

## File Structure

### Common Header (8 bytes)

| Offset | Size | Type   | Description                         |
|--------|------|--------|-------------------------------------|
| 0x00   | 4    | string | Magic bytes: "WIPF"                 |
| 0x04   | 2    | uint16 | Number of frames                    |
| 0x06   | 2    | uint16 | Bits per pixel: 8 or 24             |

### Frame Entry Table (24 bytes per frame)

After the 8-byte header, each frame has a 24-byte entry:

| Offset | Size | Type   | Description                         |
|--------|------|--------|-------------------------------------|
| 0x00   | 4    | uint32 | Image width                         |
| 0x04   | 4    | uint32 | Image height                        |
| 0x08   | 4    | int32  | X offset                            |
| 0x0C   | 4    | int32  | Y offset                            |
| 0x10   | 4    | uint32 | Unknown (usually 0)                 |
| 0x14   | 4    | uint32 | Compressed data size                |

### Frame Data

After the entry table, frame data is stored sequentially:

- **Single-frame WIP**: Entry table at 0x08, data at 0x20 (8 + 24)
- **Multi-frame WIP**: Entry table at 0x08, data at 0x08 + (frames × 24)

**For 24 BPP images:**
- Compressed data starts immediately
- No palette present

**For 8 BPP images:**
- Palette: 256 entries × 4 bytes = 0x400 bytes
  - Each entry: RGBX format (R, G, B, X)
  - X byte is unused padding
- Compressed image data follows palette

## Compression Algorithm: LZSS

The WIP format uses a custom LZSS-style compression with a sliding window.

### Parameters
- **Window size**: 0x1000 (4096) bytes
- **Control byte**: 1 byte, processed from LSB to MSB
- **Window index**: Starts at 1, wraps with `& 0xFFF`

### Encoding Format

The compressed data consists of operations encoded with a control byte:

1. **Control byte processing**:
   - Read control byte
   - Use bits from LSB to MSB
   - When bit 8 (0x100) is 0, read new control byte from input
   - Control byte is OR'd with 0xFF00 to set the "need new control" flag

2. **Literal byte** (control bit = 1):
   - Read 1 byte from input
   - Write directly to output
   - Add byte to sliding window at current window_index
   - Increment window_index (with wrap)

3. **Copy sequence** (control bit = 0):
   - Read 2 bytes from input: hi, lo
   - Calculate offset: `(hi << 4) | (lo >> 4)`
   - Calculate count: `(lo & 0x0F) + 2`  (range: 2-17 bytes)
   - Copy `count` bytes from sliding window at `offset`
   - Each copied byte is also added to the sliding window
   - Increment window_index (with wrap)

### Pseudocode

```
function DecompressLZSS(input, output_size):
    window = bytearray(0x1000)
    window_index = 1
    control = 0
    dst = 0
    pos = 0
    length = len(input)
    output = bytearray(output_size)

    while length > 0 and dst < output_size:
        control >>= 1
        if (control & 0x100) == 0:
            control = input[pos] | 0xFF00
            pos += 1
            length -= 1

        if (control & 1) != 0:  # Literal
            b = input[pos]
            pos += 1
            length -= 1
            output[dst] = b
            window[window_index] = b
            dst += 1
            window_index = (window_index + 1) & 0xFFF
        else:  # Copy from window
            hi = input[pos]
            lo = input[pos + 1]
            pos += 2
            length -= 2

            offset = (hi << 4) | (lo >> 4)
            count = (lo & 0x0F) + 2

            for i in range(count):
                b = window[offset & 0xFFF]
                output[dst] = b
                window[window_index] = b
                dst += 1
                window_index = (window_index + 1) & 0xFFF
                offset += 1

    return output
```

## Pixel Data Format

### 24 BPP Mode

The decompressed data is stored in **planar color format**:

- **Buffer allocation**: `stride * height` where `stride = width * 4`
- **Layout**: Three contiguous planes
  - Bytes 0 to (width×height-1): Blue plane
  - Bytes (width×height) to (2×width×height-1): Green plane
  - Bytes (2×width×height) to (3×width×height-1): Red plane

**Conversion to interleaved RGB:**
```
For pixel i (0 to width×height-1):
    R = raw_data[i + width×height×2]
    G = raw_data[i + width×height]
    B = raw_data[i]
```

**Note**: The original C# code outputs BGR24 format, but this implementation converts to RGB for compatibility with PNG.

### 8 BPP Mode

- **Buffer allocation**: `width * height` bytes
- **Layout**: Indexed byte values (0-255) referencing the palette
- **Palette**: 256 RGBX entries stored before compressed data

## PNG Filter Types

During development, it was discovered that the PNG files used for comparison use various filter types. The decoder must correctly handle all 5 PNG filter types:

| Type | Name    | Description                                |
|------|---------|--------------------------------------------|
| 0    | None    | No filtering                               |
| 1    | Sub     | `Recon(x) = Filt(x) + Recon(x-1)`         |
| 2    | Up      | `Recon(x) = Filt(x) + Prior(x)`           |
| 3    | Average | `Recon(x) = Filt(x) + floor((Left+Up)/2)`  |
| 4    | Paeth   | `Recon(x) = Filt(x) + Paeth(Left,Up,UpLeft)` |

**Important**: Filter type 3 (Average) was the source of the original decoding bug. Many PNG encoders use this filter for better compression, but incomplete PNG decoders only handle types 0-2.

## Multi-Frame WIP Files

WIP files can contain multiple frames. The structure:

- Frame count stored in header (offset 0x04-0x05)
- Each frame has its own 24-byte entry in the entry table
- Entry table starts at offset 0x08
- Frame data follows the entry table, stored sequentially

Example (13-frame WIP):
```
0x00-0x07: Header (WIPF + frame count + bpp)
0x08-0xBF: Entry table (13 × 24 = 312 bytes)
0xC0-...: Frame data (each frame's compressed size in its entry)
```

The `wip_tool.py` supports both single and multi-frame files:
- Decode: Extracts all frames as separate TGA files
- Encode: Combines TGA files based on INI metadata
- Split: Separates multi-frame WIP into single-frame files
- Merge: Combines single-frame WIPs back into multi-frame

## References

- Original C# implementation: `ImageWIP.cs`, `ArcWIP.cs` by morkt
- Copyright (C) 2014-2016 by morkt
- License: MIT
