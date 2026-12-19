"""Probabilité de chaque morceau lu par TrOCR : où le modèle hésite-t-il ?"""
import sys

import cv2
import easyocr
import torch
from PIL import Image

from . import ml
from .imgprep import deskew

img = deskew(cv2.imread(sys.argv[1]))
reader = easyocr.Reader(["fr"], gpu=False)
ml._load()
proc, model = ml._S["proc"], ml._S["ocr"]
tk = proc.tokenizer

for l in ml.read_lines(img, reader):
    x1, y1, x2, y2 = l["box"]
    pil = Image.fromarray(cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2RGB))
    pv = proc(pil, return_tensors="pt").pixel_values.to(ml._dev)
    with torch.no_grad():
        out = model.generate(pv, max_length=64, output_scores=True, return_dict_in_generate=True)
    sc = model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)[0]
    toks = tk.convert_ids_to_tokens(out.sequences[0, 1:].tolist())
    print("\n" + l["text"])
    print("  " + " ".join(f"{t}({float(torch.exp(s)):.2f})" for t, s in zip(toks, sc)))