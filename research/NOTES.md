# NBA 2K20 Mobile cyberface format (png####.iff) and how CF Port Tool ports 2K14 heads

Sources: `Kairo V1_fixed.apk` ("CF Port Tool Free", com.kairo.cf; its code is encrypted by a packer, so only
`assets/base_SD.iff` was usable) and BLUE CODE's 2K20 ports (Ayo Dosunmu png19337 and LaMelo Ball png19202,
SD and HD), compared with their 2K14 sources from the Cyberface Converter folder.

## Container (port/iff64.py)
- The 2K14 IFF layout with **u64 header fields**. Header is 0x310 bytes; BE file size at 0x08; no name table.
- Chunk records `[ulen, type, file offset, clen]`: chunk0 at 0x40, chunk1 at 0x78. ZLIB chunks as in 2K14.
- TOC records `[u32 crc, u32 type, u64 n, n x u64 offsets]`.

## Textures (port/mlayout.py)
| record | name | mobile format | SD | HD |
|---|---|---|---|---|
| AE2D486A | face_color | 16 = ETC2 RGBA8 | 256 | 512 |
| 1121A627 | chest_color | 15 = ETC2 RGB | 512 | 512 |
| 55FCC17E | face_normal | 7 = 2 x 8 bit: byte0 = 2K14 A (X), byte1 = G (Y) | 256 | 512 |
| 1F963CE5 | face_occlusion | 15 = ETC2 RGB | 128 | 256 |
| 835DC651 | hair_color | 1 = RGBA8 (R,G,B,A bytes) | 128 | 512 |

(base_SD.iff itself: 256 / 256 / 256 / 128 / 128.)
- Header VRAM table at 0xA8: `(flags, virtual offset)` u64 pairs; first the mesh block (`size << 10 | 0xBF`),
  then texture tails (`0x9F`) in chunk1 order, then levels grouped by mip index, largest index first
  (`0x80 + L`). Each texture keeps a fixed number of explicit levels (3, 3, 3, 2, 2); the rest is its tail.
- Physical bytes: packed in table order right after the mesh block. Virtual offsets: 16-aligned chains; the
  ports start them 0x62B00 after the mesh block and pad chunk1 with zeros to the virtual end (header 0x78).
- Texture header: byte +0xC6 = `(log2(w) - 7) << 6 | 2`, u16 w, h at +0xC8.
- face_color alpha gets a levels curve in the ports (consistent across players); their RGB changes are
  per-player grading and are not reproduced.

## Mesh (port/engine.py, port/mmesh.py)
Same vertex format as 2K14 (positions SHORT4N, 28-byte stream, AO float). The port keeps base_SD's chunk0 and
the first 0x8C3E0 bytes of chunk1 as they are and:
- appends positions (16-aligned) and AO to chunk0; repoints the stream records at chunk0 0x13DB0 / 0x13DD0 /
  0x13DF0 (size, u64 pointer; chunk0 pointers self-relative | 1, chunk1 pointers offset | 1); vertex count 0x13D84.
- appends the 2K14 strip index buffer (+16 copies of its last index) to chunk1 at 0x8C3E0; count at chunk0
  0x510, pointer at 0x518. Then the 28-byte stream (32-aligned), mesh block end 32-aligned.
- primitive records (0x50 bytes) at 0x13750: the 13 2K14 parts (start, count, count-2, minV, numV); the base's
  second hair part becomes the 16 degenerate indices.
- Face skeleton: 64-byte records (2K14: 48), world at +32, offset at +48. The ports keep base_SD's. Copying the 2K14 face bones (tried as an option, removed 2026-11-26) distorts the face in game: they sit 2-3 units off the mobile bind pose around the brows, lids and cheeks.

Result: chunk0 byte-identical to the BLUE CODE ports; header equal except compressed sizes.

## Color multiplier in the texture headers (found 2026-12-19, in the engine since 1.1.0: set_skin)
- Texture header +0x40 = 4 floats color multiplier, +0x50 = its reciprocals. Applied in linear light.
- base_SD's face_color has (0.402, 0.2232, 0.1845) and chest_color (0.8469, 0.5906, 0.4179): the base player's own
  values. Every port so far (the APK's, BLUE CODE's, ours) keeps them, so ported faces come out dark and red
  (BLUE CODE grades the face texture paler to make up for it). 2K14 headers have the same field, always 1.
- Two in-game screenshots of a Caitlin Clark port fit it: the light is equal in R, G and B once it is applied.
- 45 2K14 heads checked: always 1. Approved in game on png7706 (Caitlin): face 0.60 grey; arms 0.54 / 0.56 / 0.65, i.e.
  0.56 luminance with the hue half way from the arm texture's skin to the face's. Only that player is checked in game.

## face_color alpha is a mask, not opacity (fixed in 1.1.1: engine.resize)
Pillow's RGBA resize weights colors by alpha, so 1.0.0 and 1.1.0 turned hair, brow and beard areas black with colored specks.

## Two hair parts and padded tails (1.1.2, png4140)
primitive record 13 of the base is a second hair part; 2K14 heads with 14 parts fill it. Some 2K14 saves round each texture tail up to 16 bytes; the VRAM block table holds the rounded sizes (layout.tail_pads).

## Wide textures and three hair parts (1.2.0, Anthony Davis USA)
RED MC style files (no VRAM block table) may hold non-square textures (hair_color 2048x1024): a plain chain down to 1x1, each side halving. The port makes them square.
Prims 12-14 of that head are hair with one material and one bone palette; 13 and 14 become one strip (engine.join_hair).

## Texture order (1.2.1, png1013 LeBron)
The chunk1 record's type (5 / 6) does not tell the order. Block table present (value 5 at record +28): packed. No table: one plain chain per texture.

## Black dots from color blocks with c0 <= c1 (1.1.3, engine.fix_blocks)
DXT5 color blocks always blend four colors, but texture2ddecoder applies DXT1's three-color rule (index 3 = black) to them.
One 2K14 head has flat blocks (c0 == c1) with stray index 3 texels, in the DXT5 face and the DXT1 chest. DXT1 is only
repaired when no block has c0 < c1, so textures that really use the black mode are left alone. 1 of 88 heads had them.

## Raised eyelids (1.1.4, engine.lower_lids)
The Cyberface Converter's new eyelids (2026-12-20) store the upper lid skin raised and move bones 48 / 50 to match. The port
keeps the mobile skeleton, so the lids stayed up and the eyes looked wide. The raise (lid weight x bone move) is taken out of
the face, eye AO, lashes and lid corners. Detected by the upper lid bones being off their stock place with no sideways move
while the lower two are stock. 280 of 315 2K14 heads checked have the stock place; other bone edits are left alone.
Previews only so far, not checked in game. By an estimate of the 2K14 blink, the lids then stop short of closing fully.
