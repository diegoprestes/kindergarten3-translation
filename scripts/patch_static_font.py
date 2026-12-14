#!/usr/bin/env python3
"""Generate Crayawn PT-BR SDF glyphs offline; no dynamic font mode.
Read the previously translated asset, append static atlas pixels, verify
each changed object, and write a separate test patch. Never install it.
"""
import argparse
import copy
import hashlib
import io
import math
import tempfile
from pathlib import Path

from paths import ROOT
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt
from fontTools.ttLib import TTFont
from crayawn_accents import extend_crayawn, PT

ASSET = "sharedassets1.assets"
SOURCE_ID, TMP_ID, TEX_ID, MAT_ID = 498, 1013, 13, 12
GAME_DATA = Path.home() / (
    "Library/Application Support/Steam/steamapps/common/Kindergarten 3/"
    "Kindergarten3.app/Contents/Resources/Data"
)
SCALE = 4
GAP = 2

def rect(x,y,w,h):
    return {"m_X":x,"m_Y":y,"m_Width":w,"m_Height":h}

def q64(x):
    return round(x*64.0)/64.0

def render_sdf(char, point_size, padding, tt, pilfont):
    # Use unhinted design-space bounds and advances, matching the original
    # TMP metrics (validated against the actual Crayawn report).
    glyph_name=tt.getBestCmap()[ord(char)]
    glyph=tt["glyf"][glyph_name]
    glyph.recalcBounds(tt["glyf"])
    units=point_size/tt["head"].unitsPerEm
    xmin,ymin,xmax,ymax=[getattr(glyph,k)*units for k in ("xMin","yMin","xMax","yMax")]
    left,bottom=math.floor(xmin),math.floor(ymin)
    right,top=math.ceil(xmax),math.ceil(ymax)
    w,h=right-left,top-bottom
    if w<=0 or h<=0:
        raise ValueError(f"Empty glyph {char}")
    margin=padding+GAP
    # Rasterize on an oversized mask. Coordinates use a baseline anchor.
    mask_img=Image.new("L",((w+2*margin)*SCALE,(h+2*margin)*SCALE),0)
    draw=ImageDraw.Draw(mask_img)
    draw.text(((margin-left)*SCALE,(margin+top)*SCALE),char,font=pilfont,
              anchor="ls",fill=255)
    mask=np.asarray(mask_img)>=128
    if not mask.any():
        raise ValueError(f"Glyph has no rendered ink: {char}")
    ys,xs=np.nonzero(mask)
    if xs.min()<margin*SCALE-2 or ys.min()<margin*SCALE-2 or \
       xs.max()>=(margin+w)*SCALE+2 or ys.max()>=(margin+h)*SCALE+2:
        raise ValueError(f"Unexpected raster outside glyph bounds: {char}")
    # Signed distance: white inside, black outside, 128 on the contour.
    di=distance_transform_edt(mask)
    do=distance_transform_edt(~mask)
    signed=np.where(mask,di-0.5,-do+0.5)/SCALE
    spread=padding+1.0  # material gradient scale observed in original asset
    alpha=np.clip(np.rint(127.5+127.5*signed/spread),0,255).astype(np.uint8)
    down=Image.fromarray(alpha).resize((w+2*margin,h+2*margin), Image.Resampling.BOX)
    metrics={"m_Width":q64(xmax-xmin),"m_Height":q64(ymax-ymin),
        "m_HorizontalBearingX":q64(xmin),"m_HorizontalBearingY":q64(ymax),
        "m_HorizontalAdvance":q64(tt["hmtx"].metrics[glyph_name][0]*units)}
    return {"char":char,"width":w,"height":h,"margin":margin,"image":down,
            "metrics":metrics,"index":tt.getGlyphID(glyph_name)}

def extend_atlas(font, old_pixels, original_native):
    width,height=font["m_AtlasWidth"],font["m_AtlasHeight"]
    if (width,height)!=(1024,1024) or len(old_pixels)!=width*height:
        raise ValueError("Unexpected original atlas geometry/byte count.")
    if (font["m_AtlasPopulationMode"]!=0 or font["m_AtlasPadding"]!=5
        or font["m_AtlasRenderMode"]!=4165):
        raise ValueError("Expected original static font with padding 5.")
    if font["m_AtlasTextureIndex"]!=0 or font["m_AtlasTextures"]!=[{"m_FileID":0,"m_PathID":TEX_ID}]:
        raise ValueError("Unexpected atlas pointer.")
    existing_c={r["m_Unicode"] for r in font["m_CharacterTable"]}
    existing_g={r["m_Index"] for r in font["m_GlyphTable"]}
    if len(existing_g)!=len(font["m_GlyphTable"]) or len(existing_c)!=len(font["m_CharacterTable"]):
        raise ValueError("Unexpected duplicates in original glyph tables.")
    if any(ord(c) in existing_c for c in PT):
        raise ValueError("Expected original Russian atlas without accented Portuguese chars.")
    native, _=extend_crayawn(original_native)
    point=font["m_FaceInfo"]["m_PointSize"]
    with TTFont(io.BytesIO(native)) as tt:
        pilfont=ImageFont.truetype(io.BytesIO(native),round(point*SCALE))
        tiles=[render_sdf(c,point,font["m_AtlasPadding"],tt,pilfont) for c in PT]
    # Add a new region above the existing atlas. Existing x/y remain unchanged;
    # Unity serializes Alpha8 texture rows bottom-to-top. Pillow uses top-down.
    extra_height=height
    extension=Image.new("L",(width,extra_height),0)
    x,y,row_h=0,0,0
    records=[]
    used_ids=set(existing_g)
    for tile in sorted(tiles,key=lambda t:(-t["image"].height,-t["image"].width)):
        img=tile["image"]
        iw,ih=img.size
        if iw>width or ih>extra_height:
            raise ValueError("Individual glyph exceeds new atlas region.")
        if x+iw>width:
            x=0; y+=row_h; row_h=0
        if y+ih>extra_height:
            raise ValueError("Portuguese glyphs did not fit in the new static atlas region.")
        extension.paste(img,(x,y))
        # Pillow y counts from top. Unity uses lower-left atlas coordinates.
        cell_bottom=height+extra_height-(y+ih)
        m=tile["margin"]
        bounds=rect(x+m,cell_bottom+m,tile["width"],tile["height"])
        cell=rect(x,cell_bottom,iw,ih)
        index=tile["index"]
        if index in used_ids:
            index=max(used_ids)+1
        used_ids.add(index)
        glyph={"m_Index":index,"m_Metrics":tile["metrics"],"m_GlyphRect":bounds,
            "m_Scale":1.0,"m_AtlasIndex":0,"m_ClassDefinitionType":0}
        character={"m_ElementType":1,"m_Unicode":ord(tile["char"]),
            "m_GlyphIndex":index,"m_Scale":1.0}
        records.append((character,glyph,cell))
        x+=iw
        row_h=max(row_h,ih)
    if len(records)!=len(PT):
        raise ValueError("Not all accent tiles were generated.")
    patched=copy.deepcopy(font)
    patched["m_AtlasHeight"]=height+extra_height
    if "m_CreationSettings" in patched:
        patched["m_CreationSettings"]["atlasHeight"]=height+extra_height
    patched["m_CharacterTable"].extend(c for c,g,r in records)
    patched["m_GlyphTable"].extend(g for c,g,r in records)
    patched["m_UsedGlyphRects"].extend(r for c,g,r in records)
    # Do not change any original glyph coordinates, source pointer, mode, or scale.
    # Free-space data for original region remains valid; static mode doesn't pack
    # at runtime. The added cell rectangles are recorded as occupied.
    ext_pixels=extension.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()
    pixels=old_pixels+ext_pixels
    assert pixels[:len(old_pixels)]==old_pixels
    assert len(pixels)==width*(height+extra_height)
    chars={c["m_Unicode"]:c for c in patched["m_CharacterTable"]}
    glyphs={g["m_Index"]:g for g in patched["m_GlyphTable"]}
    assert len(chars)==len(existing_c)+len(PT)
    assert len(glyphs)==len(existing_g)+len(PT)
    assert all(chars[ord(c)]["m_GlyphIndex"] in glyphs for c in PT)
    assert patched["m_AtlasPopulationMode"]==0
    assert patched["m_GlyphTable"][:len(font["m_GlyphTable"])]==font["m_GlyphTable"]
    assert patched["m_CharacterTable"][:len(font["m_CharacterTable"])]==font["m_CharacterTable"]
    for _,g,r in records:
        assert r["m_Y"]>=height and r["m_Y"]+r["m_Height"]<=height+extra_height
        assert r["m_X"]>=0 and r["m_X"]+r["m_Width"]<=width
        assert g["m_GlyphRect"]["m_Width"]>0 and g["m_GlyphRect"]["m_Height"]>0
    return patched,pixels,records,extension

def sha(raw):
    return hashlib.sha256(raw).digest()

def main():
    import UnityPy
    from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game-data",type=Path,default=GAME_DATA)
    ap.add_argument("--source",type=Path,default=ROOT/"patched_ui"/ASSET)
    ap.add_argument("--output",type=Path,default=ROOT/"patched_static_fonts"/ASSET)
    args=ap.parse_args()
    if not args.source.is_file():
        ap.error("Stable dialogue + interface patch not found.")
    if args.output.resolve() in {args.source.resolve(),(args.game_data/ASSET).resolve(),
         (ROOT/"patched"/ASSET).resolve(),(ROOT/"backup"/ASSET).resolve(),
         (ROOT/"patched_ui"/ASSET).resolve()}:
        ap.error("Use a new output file; do not overwrite previous patches or game files.")
    # The installed sharedassets1.assets may already be this patch. Read the
    # original atlas from the source asset plus the untouched .resS.
    env=UnityPy.load(str(args.game_data/"globalgamemanagers.assets"),str(args.source),
                     str(args.game_data/"sharedassets1.assets.resS"))
    objs={obj.path_id:obj for obj in env.objects if obj.assets_file.name==ASSET}
    if not {SOURCE_ID,TMP_ID,TEX_ID,MAT_ID,990,1021}.issubset(objs):
        raise RuntimeError("Expected object IDs not found.")
    if ("Gosma verde. Gosma verde.".encode() not in objs[990].get_raw_data() or
        "Antes da aula".encode() not in objs[1021].get_raw_data()):
        raise RuntimeError("Source must contain existing dialogues and interface in PT-BR.")
    gen=TypeTreeGenerator(objs[TMP_ID].assets_file.unity_version)
    for dll in sorted((args.game_data/"Managed").glob("*.dll")):
        try: gen.load_dll(dll.read_bytes())
        except Exception as e: print(f"Warning: {dll.name}: {e}")
    env.typetree_generator=gen
    font=objs[TMP_ID].read_typetree()
    if font.get("m_Name")!="Crayawn_RU SDF":
        raise RuntimeError("Unexpected TMP font name.")
    texture=objs[TEX_ID].read()
    if (texture.m_Name!="Crayawn_RU SDF Atlas" or texture.m_Width!=1024 or
        texture.m_Height!=1024 or texture.m_TextureFormat!=1 or texture.m_MipCount!=1
        or texture.m_IsReadable):
        raise RuntimeError("Unexpected static texture settings.")
    stream=texture.m_StreamData
    if not stream or stream.path!="sharedassets1.assets.resS" or stream.size!=1048576 or stream.offset!=0:
        raise RuntimeError("Unexpected texture resource reference.")
    # Read the user's original external stream; never rewrite it.
    stream_file=args.game_data/Path(stream.path).name
    with stream_file.open("rb") as f:
        f.seek(stream.offset)
        original=f.read(stream.size)
    native=bytes(objs[SOURCE_ID].read().m_FontData)
    new_font,new_pixels,records,extension=extend_atlas(font,original,native)
    # Validate stream orientation on the source texture. Do not read the
    # installed asset: it may already contain the expanded atlas.
    decoded=texture.image.getchannel("A")
    expected_old=Image.frombytes("L",(1024,1024),original).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if decoded.tobytes()!=expected_old.tobytes():
        raise RuntimeError("Original texture orientation could not be verified.")
    # All local materials that sample this exact atlas must agree on dimensions.
    materials={}
    for i,obj in objs.items():
        if obj.type.name!="Material":
            continue
        mat=obj.read_typetree()
        props=mat.get("m_SavedProperties",{})
        for key,entry in props.get("m_TexEnvs",[]):
            if key=="_MainTex" and entry.get("m_Texture")=={"m_FileID":0,"m_PathID":TEX_ID}:
                floats=props.get("m_Floats",[])
                idx=next((j for j,v in enumerate(floats) if v[0]=="_TextureHeight"),None)
                if idx is None or floats[idx][1]!=1024:
                    raise RuntimeError("Unexpected material texture dimensions.")
                pair=floats[idx]
                floats[idx]=(pair[0],2048.0) if isinstance(pair,tuple) else [pair[0],2048.0]
                materials[i]=mat
    if MAT_ID not in materials:
        raise RuntimeError("Expected original font material reference not found.")
    changed={TMP_ID,TEX_ID}|set(materials)
    expected={i:sha(o.get_raw_data()) for i,o in objs.items() if i not in changed}
    # Embed exact Alpha8 bytes. No format conversion, no changes to resource
    # sidecar, no readability switch, no font DLL or source font modifications.
    texture.m_Height=2048
    texture.m_CompleteImageSize=len(new_pixels)
    texture.image_data=new_pixels
    texture.m_StreamData.path=""
    texture.m_StreamData.offset=0
    texture.m_StreamData.size=0
    texture.save()
    objs[TMP_ID].save_typetree(new_font)
    for i,mat in materials.items():
        objs[i].save_typetree(mat)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        target=Path(temp)/ASSET
        target.write_bytes(objs[TMP_ID].assets_file.save())
        reopened=UnityPy.load(str(args.game_data/"globalgamemanagers.assets"),str(target))
        reopened.typetree_generator=gen
        check={o.path_id:o for o in reopened.objects if o.assets_file.name==ASSET}
        actual={i:sha(o.get_raw_data()) for i,o in check.items() if i not in changed}
        if actual!=expected:
            raise RuntimeError("Unexpected changes to other game objects; output discarded.")
        if check[TMP_ID].read_typetree()!=new_font:
            raise RuntimeError("Reopened static TMP font mismatch.")
        for i,mat in materials.items():
            if check[i].read_typetree()!=mat:
                raise RuntimeError("Material mismatch.")
        new_tex=check[TEX_ID].read()
        if (new_tex.m_TextureFormat!=1 or new_tex.m_Height!=2048 or
            new_tex.m_Width!=1024 or new_tex.m_IsReadable or
            bytes(new_tex.image_data)!=new_pixels or new_tex.m_CompleteImageSize!=len(new_pixels)):
            raise RuntimeError("Reopened Alpha8 raw data differs.")
        expected_img=Image.frombytes("L",(1024,2048),new_pixels).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        if new_tex.image.getchannel("A").tobytes()!=expected_img.tobytes():
            raise RuntimeError("Reopened atlas image differs.")
        # Confirm the exact lower half still matches the original texture.
        if expected_img.crop((0,1024,1024,2048)).tobytes()!=decoded.tobytes():
            raise RuntimeError("Original atlas pixels changed.")
        target.replace(args.output)
    print(f"Static atlas: 1024x1024 -> 1024x2048; {len(records)} new glyphs.")
    print("Verified existing atlas pixels, existing font asset, unchanged native font, "
          "dialogs, interface, and all unrelated objects.")
    print(f"Generated {args.output.resolve()}")
    print("NO installed game files or resource sidecars changed. Font remains static.")

if __name__=="__main__":
    main()
