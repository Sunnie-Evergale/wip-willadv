#!/usr/bin/env python3
"""
WIP Format Tool - Decode/Encode/Split/Merge WIP files.

Usage:
    python wip_tool.py <wip_file>                          # Auto-decode to folder
    python wip_tool.py <input> <output> [--lazy] [--inc]
    python wip_tool.py info <wip_file>

The tool auto-detects what to do based on input/output types:
    - WIP file only        → Auto-decode to <filename>/ folder
    - WIP file + folder    → Decode (WIP to TGA + INI)
    - Folder + WIP file    → Encode (TGA + INI to WIP)
    - WIP file + WIP file  → Split/Merge based on frame count

Options:
    --lazy         Use lazy matching for better compression (slower but ~1% smaller)
    --incremental  Only recompress changed TGA files (uses stored hashes in INI)

Incremental Mode:
    The tool stores MD5 hashes in the INI file during decode. During incremental encode,
    it compares TGA hashes against the stored hashes to detect changes without needing
    to decompress original frames. This makes incremental encoding much faster.

Examples:
    python wip_tool.py maingp.wip                          # Auto-decode to maingp/
    python wip_tool.py maingp.wip maingp_decoded           # Decode to specific folder
    python wip_tool.py maingp_decoded maingp.wip           # Encode
    python wip_tool.py maingp_decoded maingp.wip --lazy    # Better compression
    python wip_tool.py maingp_decoded maingp.wip --inc     # Only recompress changed files
    python wip_tool.py info maingp.wip                     # Show info
"""

import sys
import struct
import os
import hashlib
from configparser import ConfigParser
from glob import glob


class LZSSDecoder:
    """LZSS decoder for WIP format."""

    def decode(self, input_data: bytes, output_size: int) -> bytearray:
        output = bytearray(output_size)
        window = bytearray(0x1000)
        window_index = 1
        control = 0
        dst = 0
        pos = 0
        length = len(input_data)

        while length > 0 and dst < output_size:
            control >>= 1
            if (control & 0x100) == 0:
                control = input_data[pos] | 0xFF00
                pos += 1
                length -= 1

            if (control & 1) != 0:
                if length < 1 or dst >= output_size:
                    break
                b = input_data[pos]
                pos += 1
                length -= 1
                output[dst] = b
                window[window_index] = b
                dst += 1
                window_index = (window_index + 1) & 0xFFF
            else:
                if length < 2 or dst >= output_size:
                    break
                hi = input_data[pos]
                lo = input_data[pos + 1]
                pos += 2
                length -= 2
                offset = (hi << 4) | (lo >> 4)
                count = (lo & 0x0F) + 2

                for _ in range(count):
                    if dst >= output_size:
                        break
                    b = window[offset & 0xFFF]
                    output[dst] = b
                    window[window_index] = b
                    dst += 1
                    window_index = (window_index + 1) & 0xFFF
                    offset += 1

        return output


class LZSSEncoder:
    """LZSS encoder with proper compression (matching decoder window behavior)."""

    def __init__(self, lazy=False):
        """Initialize encoder.

        Args:
            lazy: If True, use lazy matching for better compression (slower)
        """
        self.lazy = lazy

    def encode(self, input_data: bytes) -> bytes:
        output = bytearray()
        pos = 0
        length = len(input_data)

        # Simulate decoder's window state
        window = bytearray(0x1000)
        window_index = 1

        def check_match(offset, start_pos, max_len, cur_wi):
            """Check how many bytes match, accounting for self-referencing."""
            match_len = 0
            for i in range(max_len):
                if start_pos + i >= length:
                    break

                read_pos = offset + i
                if read_pos >= cur_wi:
                    cycle_len = cur_wi - offset
                    read_pos = offset + ((read_pos - cur_wi) % cycle_len)

                w_byte = window[read_pos & 0xFFF]
                if w_byte != input_data[start_pos + i]:
                    break
                match_len += 1
            return match_len

        def find_best_match(search_pos, cur_wi):
            """Find best match at given position."""
            best_offset = 0
            best_length = 0
            min_match = 3
            max_match = 17

            for w_pos in range(1, min(cur_wi, 0x1000)):
                if window[w_pos] != input_data[search_pos]:
                    continue
                match_len = check_match(w_pos, search_pos, max_match, cur_wi)
                if match_len >= min_match and match_len > best_length:
                    best_offset = w_pos
                    best_length = match_len
                    if match_len >= max_match:
                        break
            return best_offset, best_length

        while pos < length:
            control_pos = len(output)
            output.append(0)
            control_bits = 0

            for bit in range(8):
                if pos >= length:
                    break

                best_offset, best_length = find_best_match(pos, window_index)

                if self.lazy and best_length >= 3 and best_length < 17:
                    # Lazy matching: check if next position has better match
                    # Temporarily update window for literal at current position
                    temp_wi = window_index + 1
                    next_offset, next_length = find_best_match(pos + 1, temp_wi)

                    # If next match is better, output literal and use next match
                    if next_length > best_length:
                        best_offset = 0  # Force literal
                        best_length = 0

                if best_length >= 3:
                    # Use copy command (bit = 0)
                    hi = (best_offset >> 4) & 0xFF
                    lo = ((best_offset & 0x0F) << 4) | ((best_length - 2) & 0x0F)
                    output.append(hi)
                    output.append(lo)

                    for i in range(best_length):
                        b = window[(best_offset + i) & 0xFFF]
                        window[window_index] = b
                        window_index = (window_index + 1) & 0xFFF

                    pos += best_length
                else:
                    # Use literal (bit = 1)
                    control_bits |= (1 << bit)
                    output.append(input_data[pos])
                    window[window_index] = input_data[pos]
                    window_index = (window_index + 1) & 0xFFF
                    pos += 1

            output[control_pos] = control_bits

        return bytes(output)


def read_wip(wip_file: str) -> dict:
    """Read WIP file header, entries, and frame data."""
    with open(wip_file, 'rb') as f:
        magic = f.read(4)
        if magic != b'WIPF':
            raise ValueError(f"Invalid WIP file: {wip_file}")

        frames = struct.unpack('<H', f.read(2))[0]
        bpp = struct.unpack('<H', f.read(2))[0]

        entries = []
        for i in range(frames):
            entry_data = f.read(24)
            entries.append({
                'width': struct.unpack('<I', entry_data[0:4])[0],
                'height': struct.unpack('<I', entry_data[4:8])[0],
                'x': struct.unpack('<I', entry_data[8:12])[0],
                'y': struct.unpack('<I', entry_data[12:16])[0],
                'z': struct.unpack('<I', entry_data[16:20])[0],
                'size': struct.unpack('<I', entry_data[20:24])[0]
            })

        # Read frame data
        frame_datas = []
        for entry in entries:
            frame_datas.append(f.read(entry['size']))

    return {'magic': magic, 'frames': frames, 'bpp': bpp, 'entries': entries, 'data': frame_datas}


def write_wip(output_file: str, header: dict, entries: list, frame_datas: list):
    """Write WIP file."""
    with open(output_file, 'wb') as f:
        f.write(b'WIPF')
        f.write(struct.pack('<H', header['frames']))
        f.write(struct.pack('<H', header['bpp']))

        for entry in entries:
            f.write(struct.pack('<IIIIII',
                entry['width'], entry['height'],
                entry['x'], entry['y'], entry['z'], entry['size']))

        for data in frame_datas:
            f.write(data)


def generate_ini_from_header(header: dict, ini_path: str, frame_hashes: list = None):
    """Generate INI file from WIP header.

    Args:
        header: WIP header dict
        ini_path: Output INI file path
        frame_hashes: Optional list of MD5 hashes for each frame (for incremental mode)
    """
    config = ConfigParser()
    config.add_section('WIPF')
    config.set('WIPF', 'ImgCount', str(header['frames']))
    config.set('WIPF', 'BitDepth', str(header['bpp']))

    for i, entry in enumerate(header['entries']):
        section = f'WIPF_{i}'
        config.add_section(section)
        config.set(section, 'Width', str(entry['width']))
        config.set(section, 'Height', str(entry['height']))
        config.set(section, 'X', str(entry['x']))
        config.set(section, 'Y', str(entry['y']))
        config.set(section, 'Unknown', str(entry['z']))
        if frame_hashes and i < len(frame_hashes):
            config.set(section, 'Hash', frame_hashes[i])

    with open(ini_path, 'w') as f:
        config.write(f)


def decode_wip(wip_file: str, output_folder: str):
    """Decode WIP file to TGA format."""
    os.makedirs(output_folder, exist_ok=True)

    wip = read_wip(wip_file)
    decoder = LZSSDecoder()
    base_name = os.path.splitext(os.path.basename(wip_file))[0]

    print(f"Decoding: {wip_file}")
    print(f"Frames: {wip['frames']}, BPP: {wip['bpp']}")
    print("="*50)

    frame_hashes = []  # Store hashes for incremental mode

    for i, (entry, data) in enumerate(zip(wip['entries'], wip['data'])):
        print(f"Frame {i:2d}: {entry['width']:4d}x{entry['height']:4d}, {len(data):6d} bytes", end='')

        # Decompress
        output_size = entry['width'] * entry['height'] * 3
        decompressed = decoder.decode(data, output_size)

        # Convert planar to BGR
        pixel_count = entry['width'] * entry['height']
        bgr_data = bytearray(pixel_count * 3)
        for j in range(pixel_count):
            bgr_data[j * 3] = decompressed[j]
            bgr_data[j * 3 + 1] = decompressed[j + pixel_count]
            bgr_data[j * 3 + 2] = decompressed[j + pixel_count * 2]

        # Flip vertically for TGA
        row_size = entry['width'] * 3
        flipped = bytearray(pixel_count * 3)
        for y in range(entry['height']):
            src = y * row_size
            dst = (entry['height'] - 1 - y) * row_size
            flipped[dst:dst + row_size] = bgr_data[src:src + row_size]

        # Compute hash of TGA pixel data (for incremental mode)
        frame_hashes.append(hashlib.md5(bytes(flipped)).hexdigest())

        # Write TGA
        tga_path = os.path.join(output_folder, f'{base_name}_{i}.tga')
        with open(tga_path, 'wb') as f:
            f.write(struct.pack('<B', 0))  # ID length
            f.write(struct.pack('<B', 0))  # Color map type
            f.write(struct.pack('<B', 2))  # Image type
            f.write(struct.pack('<H', 0))  # Color map origin
            f.write(struct.pack('<H', 0))  # Color map length
            f.write(struct.pack('<B', 0x18))  # Color map entry size (24)
            f.write(struct.pack('<H', 0))  # X origin
            f.write(struct.pack('<H', 0))  # Y origin
            f.write(struct.pack('<H', entry['width']))
            f.write(struct.pack('<H', entry['height']))
            f.write(struct.pack('<B', 24))  # Pixel depth
            f.write(struct.pack('<B', 0))   # Image descriptor
            f.write(flipped)

        print(f" -> {os.path.getsize(tga_path):7d} bytes")

    # Generate INI with hashes
    ini_path = os.path.join(output_folder, f'{base_name}.ini')
    generate_ini_from_header(wip, ini_path, frame_hashes)

    print("="*50)
    print(f"Done! Output: {output_folder}")


def encode_wip(input_folder: str, output_wip: str, ini_file: str = None, lazy: bool = False, incremental: bool = False):
    """Encode TGA files to WIP format.

    Args:
        input_folder: Folder containing TGA and INI files
        output_wip: Output WIP file path
        ini_file: Optional INI file path (auto-detected if None)
        lazy: Use lazy matching for better compression
        incremental: Only recompress changed TGA files
    """
    # Find INI file
    if ini_file is None:
        ini_files = glob(os.path.join(input_folder, '*.ini'))
        if not ini_files:
            print("Error: No INI file found")
            return 1
        ini_file = ini_files[0]

    config = ConfigParser()
    config.read(ini_file)

    frames = config.getint('WIPF', 'ImgCount')
    bpp = config.getint('WIPF', 'BitDepth')
    base_name = os.path.splitext(os.path.basename(ini_file))[0]

    print(f"Encoding: {output_wip}")
    print(f"Frames: {frames}, BPP: {bpp}, Lazy: {lazy}, Incremental: {incremental}")
    print("="*50)

    encoder = LZSSEncoder(lazy=lazy)
    entries = []
    frame_datas = []

    # For incremental mode, try to load original WIP
    original_wip = None
    use_ini_hashes = False
    if incremental:
        # Look for original WIP file
        original_path = os.path.join(input_folder, f'{base_name}.wip')
        if os.path.exists(original_path):
            original_wip = read_wip(original_path)
            # Check if INI has hashes (fast path)
            has_hashes = all(config.has_option(f'WIPF_{i}', 'Hash') for i in range(min(frames, len(original_wip['entries']))))
            if has_hashes:
                use_ini_hashes = True
                print(f"Found original: {original_path}")
                print(f"Using INI-stored hashes for incremental mode (fast)")
            else:
                print(f"Found original: {original_path}")
                print(f"Using decompression for hash comparison (INI has no hashes)")
            print()

    def get_tga_hash(tga_path, width, height):
        """Get hash of TGA pixel data."""
        with open(tga_path, 'rb') as f:
            f.read(18)  # Skip header
            pixel_data = f.read(width * height * 3)
        return hashlib.md5(pixel_data).hexdigest()

    def get_frame_hash(decompressed_data, width, height):
        """Get hash of decompressed planar data converted to TGA format."""
        # Convert planar back to interleaved (same as TGA stores)
        pixel_count = width * height
        row_size = width * 3
        # Unflip and de-planarize
        tga_style = bytearray(pixel_count * 3)
        for y in range(height):
            src_row = (height - 1 - y) * row_size
            for x in range(width):
                src = src_row + x * 3
                idx = y * width + x
                tga_style[src] = decompressed_data[idx]
                tga_style[src + 1] = decompressed_data[idx + pixel_count]
                tga_style[src + 2] = decompressed_data[idx + pixel_count * 2]
        return hashlib.md5(bytes(tga_style)).hexdigest()

    frame_hashes = []  # Track hashes for new INI

    for i in range(frames):
        section = f'WIPF_{i}'
        width = config.getint(section, 'Width')
        height = config.getint(section, 'Height')
        x = config.getint(section, 'X')
        y = config.getint(section, 'Y')
        z = config.getint(section, 'Unknown')
        stored_hash = config.get(section, 'Hash') if config.has_option(section, 'Hash') else None

        # Find TGA file
        tga_path = os.path.join(input_folder, f'{base_name}_{i}.tga')
        if not os.path.exists(tga_path):
            tga_files = glob(os.path.join(input_folder, f'*_{i}.tga'))
            if tga_files:
                tga_path = tga_files[0]

        if not os.path.exists(tga_path):
            print(f"Frame {i:2d}: TGA not found")
            frame_hashes.append('')
            continue

        print(f"Frame {i:2d}: {width:4d}x{height:4d}", end='')

        # Compute current TGA hash
        tga_hash = get_tga_hash(tga_path, width, height)

        # Check if we can skip compression (incremental mode)
        if incremental and original_wip and i < len(original_wip['entries']):
            entry = original_wip['entries'][i]
            if entry['width'] == width and entry['height'] == height:
                # Try INI-stored hash first (fast path)
                if use_ini_hashes and stored_hash:
                    if tga_hash == stored_hash:
                        print(f" -> unchanged ({entry['size']:6d} bytes, reused)")
                        entries.append({'width': width, 'height': height, 'x': x, 'y': y, 'z': z, 'size': entry['size']})
                        frame_datas.append(original_wip['data'][i])
                        frame_hashes.append(stored_hash)
                        continue
                    else:
                        print(f" -> modified", end='')
                else:
                    # Fallback: decompress and compare
                    decoder = LZSSDecoder()
                    original_decompressed = decoder.decode(original_wip['data'][i], width * height * 3)
                    original_hash = get_frame_hash(original_decompressed, width, height)

                    if tga_hash == original_hash:
                        print(f" -> unchanged ({entry['size']:6d} bytes, reused)")
                        entries.append({'width': width, 'height': height, 'x': x, 'y': y, 'z': z, 'size': entry['size']})
                        frame_datas.append(original_wip['data'][i])
                        frame_hashes.append(tga_hash)
                        continue
                    else:
                        print(f" -> modified", end='')

        print(" -> compressing...", end='')

        # Read TGA
        with open(tga_path, 'rb') as f:
            f.read(18)  # Skip header
            pixel_data = f.read(width * height * 3)

        # Unflip and convert to planar
        pixel_count = width * height
        row_size = width * 3
        unflipped = bytearray(pixel_count * 3)
        for row in range(height):
            src = row * row_size
            dst = (height - 1 - row) * row_size
            unflipped[dst:dst + row_size] = pixel_data[src:src + row_size]

        planar = bytearray(pixel_count * 3)
        for j in range(pixel_count):
            planar[j] = unflipped[j * 3]
            planar[j + pixel_count] = unflipped[j * 3 + 1]
            planar[j + pixel_count * 2] = unflipped[j * 3 + 2]

        # Compress
        compressed = encoder.encode(planar)

        entries.append({'width': width, 'height': height, 'x': x, 'y': y, 'z': z, 'size': len(compressed)})
        frame_datas.append(compressed)
        frame_hashes.append(tga_hash)

        print(f" -> {len(compressed):7d} bytes")

    # Write WIP
    write_wip(output_wip, {'frames': frames, 'bpp': bpp}, entries, frame_datas)

    # Update INI with new hashes
    generate_ini_from_header({'frames': frames, 'bpp': bpp, 'entries': entries}, ini_file, frame_hashes)

    print("="*50)
    print(f"Created: {output_wip} ({os.path.getsize(output_wip)} bytes)")


def split_wip(wip_file: str, output_folder: str):
    """Split multi-frame WIP into individual frame WIP files."""
    os.makedirs(output_folder, exist_ok=True)

    wip = read_wip(wip_file)
    base_name = os.path.splitext(os.path.basename(wip_file))[0]

    print(f"Splitting: {wip_file}")
    print(f"Frames: {wip['frames']}")
    print("="*50)

    for i, (entry, data) in enumerate(zip(wip['entries'], wip['data'])):
        frame_path = os.path.join(output_folder, f'{base_name}#{i:04d}.wip')

        # Write single-frame WIP
        write_wip(frame_path,
            {'frames': 1, 'bpp': wip['bpp']},
            [entry],
            [data])

        print(f"Frame {i:2d}: {entry['width']:4d}x{entry['height']:4d} -> {os.path.basename(frame_path)}")

    print("="*50)
    print(f"Done! Output: {output_folder}")


def merge_wip(input_folder: str, output_wip: str):
    """Merge split WIP files into multi-frame WIP."""
    # Find all split WIP files
    wip_files = sorted(glob(os.path.join(input_folder, '*.wip')))
    if not wip_files:
        print("Error: No WIP files found")
        return 1

    print(f"Merging {len(wip_files)} WIP files")
    print("="*50)

    entries = []
    frame_datas = []
    bpp = 24  # Default

    for wip_file in wip_files:
        wip = read_wip(wip_file)
        if wip['frames'] != 1:
            print(f"Skipping {os.path.basename(wip_file)}: not a single-frame WIP")
            continue

        bpp = wip['bpp']
        entries.append(wip['entries'][0])
        frame_datas.append(wip['data'][0])

        entry = wip['entries'][0]
        print(f"Frame: {entry['width']:4d}x{entry['height']:4d} <- {os.path.basename(wip_file)}")

    # Write merged WIP
    write_wip(output_wip, {'frames': len(entries), 'bpp': bpp}, entries, frame_datas)

    # Generate INI
    ini_path = os.path.splitext(output_wip)[0] + '.ini'
    generate_ini_from_header({'frames': len(entries), 'bpp': bpp, 'entries': entries}, ini_path)

    print("="*50)
    print(f"Created: {output_wip} ({os.path.getsize(output_wip)} bytes)")
    print(f"INI: {ini_path}")


def generate_ini(wip_file: str, output_ini: str = None):
    """Generate INI file from WIP file."""
    wip = read_wip(wip_file)
    if output_ini is None:
        output_ini = os.path.splitext(wip_file)[0] + '.ini'
    generate_ini_from_header(wip, output_ini)
    print(f"Generated: {output_ini}")


def show_info(wip_file: str):
    """Show WIP file information."""
    wip = read_wip(wip_file)
    print(f"File: {wip_file}")
    print(f"Format: WIPF")
    print(f"Frames: {wip['frames']}")
    print(f"BPP: {wip['bpp']}")
    print(f"Type: {'Multi-frame' if wip['frames'] > 1 else 'Single-frame'}")
    print()
    print("Frames:")
    for i, entry in enumerate(wip['entries']):
        print(f"  [{i:2d}] {entry['width']:4d}x{entry['height']:4d} at ({entry['x']},{entry['y']}), {entry['size']:6d} bytes")


def main():
    # Check for flags
    lazy = '--lazy' in sys.argv
    incremental = '--incremental' in sys.argv or '--inc' in sys.argv
    args = [a for a in sys.argv[1:] if a not in ('--lazy', '--incremental', '--inc')]

    if not args:
        print(__doc__)
        return 1

    arg1 = args[0]

    # Handle 'info' command
    if arg1 == 'info':
        if len(args) < 2:
            print("Usage: python wip_tool.py info <wip_file>")
            return 1
        show_info(args[1])
        return 0

    # Handle explicit commands for backwards compatibility
    if arg1 in ('decode', 'encode', 'split', 'merge', 'generate-ini'):
        cmd = arg1
        if cmd == 'decode':
            if len(args) < 3:
                print("Usage: python wip_tool.py decode <input_wip> <output_folder>")
                return 1
            decode_wip(args[1], args[2])
        elif cmd == 'encode':
            if len(args) < 3:
                print("Usage: python wip_tool.py encode <input_folder> <output_wip> [ini_file] [--lazy] [--incremental]")
                return 1
            ini = args[3] if len(args) > 3 else None
            encode_wip(args[1], args[2], ini, lazy=lazy, incremental=incremental)
        elif cmd == 'split':
            if len(args) < 3:
                print("Usage: python wip_tool.py split <input_wip> <output_folder>")
                return 1
            split_wip(args[1], args[2])
        elif cmd == 'merge':
            if len(args) < 3:
                print("Usage: python wip_tool.py merge <input_folder> <output_wip>")
                return 1
            merge_wip(args[1], args[2])
        elif cmd == 'generate-ini':
            if len(args) < 2:
                print("Usage: python wip_tool.py generate-ini <input_wip> [output_ini]")
                return 1
            output = args[2] if len(args) > 2 else None
            generate_ini(args[1], output)
        return 0

    # Auto-detect mode
    if len(args) < 2:
        # Single argument - check if it's a WIP file
        if arg1.endswith('.wip') and os.path.exists(arg1):
            # Auto-decode: create folder from filename
            output_folder = os.path.splitext(arg1)[0]
            print(f"Auto-decode: {arg1} -> {output_folder}/")
            print()
            decode_wip(arg1, output_folder)
            return 0
        else:
            print(__doc__)
        return 1

    input_path = arg1
    output_path = args[1]

    input_is_wip = input_path.endswith('.wip') and os.path.exists(input_path)
    input_is_folder = os.path.isdir(input_path)
    output_is_wip = output_path.endswith('.wip')
    output_is_folder = not output_is_wip  # Assume non-.wip is folder

    if input_is_wip and output_is_folder:
        # WIP file -> folder: DECODE
        print(f"Auto-detected: Decode WIP to folder")
        print()
        wip = read_wip(input_path)
        if wip['frames'] > 1:
            print(f"Multi-frame WIP ({wip['frames']} frames)")
        else:
            print(f"Single-frame WIP")
        print()
        decode_wip(input_path, output_path)

    elif input_is_folder and output_is_wip:
        # Folder -> WIP file: ENCODE
        print(f"Auto-detected: Encode folder to WIP")
        if lazy:
            print("(using lazy matching for better compression)")
        if incremental:
            print("(incremental mode - only recompressing changed files)")
        print()
        encode_wip(input_path, output_path, lazy=lazy, incremental=incremental)

    elif input_is_wip and output_is_wip:
        # WIP -> WIP: Check if splitting or just copying
        wip = read_wip(input_path)
        if wip['frames'] > 1:
            print(f"Auto-detected: Split multi-frame WIP to single-frame files")
            print()
            # Create folder from output path
            output_folder = os.path.splitext(output_path)[0] + '_split'
            split_wip(input_path, output_folder)
        else:
            print(f"Single-frame WIP - nothing to split")
            print(f"Use: cp {input_path} {output_path}")

    else:
        print(f"Cannot determine operation for:")
        print(f"  Input: {input_path} ({'folder' if input_is_folder else 'WIP' if input_is_wip else 'unknown'})")
        print(f"  Output: {output_path} ({'WIP' if output_is_wip else 'folder'})")
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(main())
