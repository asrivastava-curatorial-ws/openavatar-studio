"""Turns an AI4Bharat Indic-TTS voice (FastPitch + HiFi-GAN, MIT) into three small ONNX files that need no PyTorch to run.

    pip install torch onnx onnxruntime
    wget -c https://github.com/AI4Bharat/Indic-TTS/releases/download/v1-checkpoints-release/kn.zip && unzip kn.zip
    python tools/indic_voice.py kn packs/voice-kn-indictts --language kn --female Kaveri --male Basava

Large tables are stored in half precision and the attention layers in 8 bits; the sound is the same to the ear.
"""

from __future__ import annotations

import argparse
import json
import math
import tempfile
from pathlib import Path

import numpy as np
import onnx
import torch
from onnx import TensorProto, helper, numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic
from torch import nn
from torch.nn import functional as F

NAMES = {"kn": "Kannada", "as": "Assamese", "hi": "Hindi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu", "ml": "Malayalam", "mr": "Marathi", "gu": "Gujarati", "or": "Odia", "pa": "Punjabi"}
H = 512  # hidden channels of every released voice


class Attn(nn.Module):
    """Single-head self-attention with MultiheadAttention's weight names, written so lengths stay dynamic."""
    def __init__(s, c):
        super().__init__()
        s.in_proj_weight, s.in_proj_bias = nn.Parameter(torch.zeros(3 * c, c)), nn.Parameter(torch.zeros(3 * c))
        s.out_proj, s.c = nn.Linear(c, c), c

    def forward(s, x):  # [B, T, C]
        q, k, v = F.linear(x, s.in_proj_weight, s.in_proj_bias).split(s.c, dim=-1)
        return s.out_proj(torch.softmax(q @ k.transpose(1, 2) / math.sqrt(s.c), dim=-1) @ v)


class FFT(nn.Module):
    def __init__(s, c=H, h=1024, heads=1):
        super().__init__()
        s.self_attn = Attn(c)
        s.conv1, s.conv2 = nn.Conv1d(c, h, 3, padding=1), nn.Conv1d(h, c, 3, padding=1)
        s.norm1, s.norm2 = nn.LayerNorm(c), nn.LayerNorm(c)

    def forward(s, x):  # [B, C, T]
        x = x.transpose(1, 2)
        a = s.self_attn(x)
        x = s.norm1(x + a + a).transpose(1, 2)  # the training code adds the attention twice
        x = x + s.conv2(F.relu(s.conv1(x)))
        return s.norm2(x.transpose(1, 2)).transpose(1, 2)


class CLN(nn.Module):
    def __init__(s, c):
        super().__init__()
        s.gamma, s.beta = nn.Parameter(torch.ones(1, c, 1)), nn.Parameter(torch.zeros(1, c, 1))

    def forward(s, x):
        m = x.mean(1, keepdim=True)
        v = ((x - m) ** 2).mean(1, keepdim=True)
        return (x - m) * torch.rsqrt(v + 1e-4) * s.gamma + s.beta


class Pred(nn.Module):
    def __init__(s, c=H, h=256):
        super().__init__()
        s.conv_1, s.norm_1 = nn.Conv1d(c, h, 3, padding=1), CLN(h)
        s.conv_2, s.norm_2 = nn.Conv1d(h, h, 3, padding=1), CLN(h)
        s.proj = nn.Conv1d(h, 1, 1)

    def forward(s, x):
        x = s.norm_1(torch.relu(s.conv_1(x)))
        x = s.norm_2(torch.relu(s.conv_2(x)))
        return s.proj(x)


class Block(nn.Module):
    def __init__(s, n):
        super().__init__()
        s.fft_layers = nn.ModuleList([FFT() for _ in range(n)])

    def forward(s, x):
        for l in s.fft_layers:
            x = l(x)
        return x


class Enc(nn.Module):
    def __init__(s):
        super().__init__()
        s.encoder = Block(6)


class DecIn(nn.Module):
    def __init__(s):
        super().__init__()
        s.transformer_block, s.postnet = Block(6), nn.Conv1d(H, 80, 1)


class Dec(nn.Module):
    def __init__(s):
        super().__init__()
        s.decoder = DecIn()


class Pos(nn.Module):
    def __init__(s, pe):
        super().__init__()
        s.scale = nn.Parameter(torch.ones(1))
        s.register_buffer("pe", pe)


class Encoder(nn.Module):
    """ids, speaker -> durations (frames), conditioned text features"""
    def __init__(s, m):
        super().__init__(); s.m = m

    def forward(s, ids, sid):
        m = s.m
        o = m.encoder.encoder(m.emb(ids).transpose(1, 2)) + m.emb_g(sid).unsqueeze(-1)
        d = torch.clamp(torch.exp(m.duration_predictor(o)) - 1, min=1.0).squeeze(1)
        p = m.pitch_predictor(o)
        return d, o + m.pitch_emb(p), p.squeeze(1)


class Decoder(nn.Module):
    """expanded text features [1, C, frames] -> mel"""
    def __init__(s, m):
        super().__init__(); s.m = m

    def forward(s, x):
        m = s.m
        x = x * math.sqrt(H) + m.pos_encoder.scale * m.pos_encoder.pe[:, :, : x.shape[2]]
        return m.decoder.decoder.postnet(m.decoder.decoder.transformer_block(x))


class FP(nn.Module):
    def __init__(s, n_chars, n_spk, g, pe):
        super().__init__()
        s.emb, s.emb_g = nn.Embedding(n_chars, H), nn.Embedding(n_spk, g)
        s.encoder, s.decoder, s.pos_encoder = Enc(), Dec(), Pos(pe)
        s.duration_predictor, s.pitch_predictor = Pred(), Pred()
        s.pitch_emb = nn.Conv1d(1, H, 3, padding=1)


class Res(nn.Module):
    def __init__(s, c, k, dil):
        super().__init__()
        s.convs1 = nn.ModuleList([nn.Conv1d(c, c, k, dilation=d, padding=(k * d - d) // 2) for d in dil])
        s.convs2 = nn.ModuleList([nn.Conv1d(c, c, k, padding=(k - 1) // 2) for _ in dil])

    def forward(s, x):
        for a, b in zip(s.convs1, s.convs2):
            x = x + b(F.leaky_relu(a(F.leaky_relu(x, 0.1)), 0.1))
        return x


class Gen(nn.Module):
    def __init__(s):
        super().__init__()
        ch, fac, ker = 512, [8, 8, 2, 2], [16, 16, 4, 4]
        s.conv_pre = nn.Conv1d(80, ch, 7, padding=3)
        s.ups = nn.ModuleList([nn.ConvTranspose1d(ch // 2 ** i, ch // 2 ** (i + 1), k, u, padding=(k - u) // 2) for i, (u, k) in enumerate(zip(fac, ker))])
        s.resblocks = nn.ModuleList([Res(ch // 2 ** (i + 1), k, (1, 3, 5)) for i in range(4) for k in (3, 7, 11)])
        s.conv_post = nn.Conv1d(ch // 16, 1, 7, padding=3)

    def forward(s, x):
        x = s.conv_pre(x)
        for i, up in enumerate(s.ups):
            x = up(F.leaky_relu(x, 0.1))
            x = sum(s.resblocks[i * 3 + j](x) for j in range(3)) / 3
        return torch.tanh(s.conv_post(F.leaky_relu(x)))


def fastpitch(folder: Path) -> tuple[FP, dict, dict]:
    cfg = json.loads((folder / "config.json").read_text())
    assert cfg["model_args"]["hidden_channels"] == H, "This voice has another size; set H."
    sd = torch.load(folder / "best_model.pth", map_location="cpu", weights_only=False)["model"]
    m = FP(sd["emb.weight"].shape[0], sd["emb_g.weight"].shape[0], sd["emb_g.weight"].shape[1], sd["pos_encoder.pe"])
    r = m.load_state_dict({k: v for k, v in sd.items() if not k.startswith("aligner")}, strict=False)
    assert set(r.missing_keys) <= {"pos_encoder.scale"} and not r.unexpected_keys, (r.missing_keys, r.unexpected_keys)  # the scale is 1 where it is not learned
    return m.eval(), cfg, torch.load(folder / "speakers.pth", map_location="cpu", weights_only=False)


def hifigan(folder: Path) -> Gen:
    raw = torch.load(folder / "best_model.pth", map_location="cpu", weights_only=False)["model"]
    raw = {k.replace("model_g.", ""): v for k, v in raw.items() if not k.startswith("model_d")}
    fused = {}
    for k, v in raw.items():
        if k.endswith("weight_g"):  # weight normalisation is only needed for training
            w = raw[k[:-1] + "v"]
            fused[k[:-2]] = v * w / w.flatten(1).norm(dim=1).view(-1, *([1] * (w.ndim - 1)))
        elif not k.endswith("weight_v"):
            fused[k] = v
    g = Gen()
    r = g.load_state_dict(fused, strict=False)
    assert not r.missing_keys, r.missing_keys
    return g.eval()


def halve(model: onnx.ModelProto) -> onnx.ModelProto:
    """Store large tables in half precision and widen them when the model is loaded."""
    casts = []
    for t in model.graph.initializer:
        if t.data_type == TensorProto.FLOAT and int(np.prod(t.dims)) > 1024:
            x, name = numpy_helper.to_array(t).astype(np.float16), t.name
            t.CopyFrom(numpy_helper.from_array(x, name + "_half"))
            casts.append(helper.make_node("Cast", [name + "_half"], [name], to=TensorProto.FLOAT))
    nodes = list(model.graph.node)
    del model.graph.node[:]
    model.graph.node.extend([*casts, *nodes])
    onnx.checker.check_model(model)
    return model


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("source", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--language", required=True)
    a.add_argument("--female", default="")
    a.add_argument("--male", default="")
    a = a.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    m, cfg, speakers = fastpitch(a.source / "fastpitch")
    voc = hifigan(a.source / "hifigan")
    ids, sid, opt = torch.randint(1, 90, (1, 40)), torch.tensor([0]), {"opset_version": 17, "dynamo": False}
    with torch.no_grad(), tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        torch.onnx.export(Encoder(m), (ids, sid), str(t / "encoder.onnx"), input_names=["ids", "sid"], output_names=["durations", "features", "pitch"],
                          dynamic_axes={"ids": {1: "t"}, "durations": {1: "t"}, "features": {2: "t"}, "pitch": {1: "t"}}, **opt)
        torch.onnx.export(Decoder(m), (torch.randn(1, H, 120),), str(t / "decoder.onnx"), input_names=["features"], output_names=["mel"], dynamic_axes={"features": {2: "f"}, "mel": {2: "f"}}, **opt)
        torch.onnx.export(voc, (torch.randn(1, 80, 120),), str(t / "vocoder.onnx"), input_names=["mel"], output_names=["audio"], dynamic_axes={"mel": {2: "f"}, "audio": {2: "s"}}, **opt)
        for n in ("encoder", "decoder"):
            quantize_dynamic(t / f"{n}.onnx", t / f"{n}8.onnx", op_types_to_quantize=["MatMul"], weight_type=QuantType.QUInt8)
            onnx.save(halve(onnx.load(t / f"{n}8.onnx")), a.out / f"{n}.onnx")
        onnx.save(halve(onnx.load(t / "vocoder.onnx")), a.out / "vocoder.onnx")
    voices = {k: {"name": getattr(a, k) or k.capitalize(), "gender": k[0].upper(), "speaker": int(v)} for k, v in speakers.items() if k in ("female", "male")}
    meta = {"language": a.language, "voices": voices, "sample_rate": cfg["audio"]["sample_rate"], "hop": cfg["audio"]["hop_length"], "characters": cfg["characters"]}
    (a.out / "voice.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    (a.out / "pack.json").write_text(json.dumps({"id": f"voice-{a.language}-indictts", "kind": "tts", "title": f"{NAMES.get(a.language, a.language)} voices (AI4Bharat Indic-TTS)", "languages": [a.language], "license": "MIT",
                                                 "source": "https://github.com/AI4Bharat/Indic-TTS", "version": "1"}, ensure_ascii=False, indent=1), "utf-8")
    print(", ".join(f"{f.name} {f.stat().st_size / 1e6:.0f} MB" for f in sorted(a.out.glob("*.onnx"))), "voices:", ", ".join(v["name"] for v in voices.values()))


if __name__ == "__main__":
    main()
