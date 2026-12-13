"""Catalogue-constrained BGR CTC printing decoder over PP-OCRv5 log-probabilities.

Scores a known card's legal paper collector footers directly against the local
PP-OCRv5 CTC emission matrix, gated by independent per-field log-probability
floors and runner-up margins to enforce zero false accepts under LOPO.
"""
from functools import lru_cache
import json
import re

from . import accessory_fetch, precons, scan, scan_set_model
from .accessory_fetch import MAX_IMAGE

CODE_LP_FLOOR = -8.0
NUM_LP_FLOOR = -9.0
SHARP_TOT_FLOOR = -22.0
SINGLE_TOT_FLOOR = -18.0
SINGLE_MARGIN = 5.0
TWO_SHARP_MARGIN = 6.0
JOINT_TOT_FLOOR = -38.0
JOINT_MARGIN = 7.0

SEPS_CODE = ("", "·", " ", "-", ".", "*", "O", "I", "A", "E")
RARITY_PREFIXES = ("C", "U", "R", "M", "L", "S", "P")
_PRIMARY_LANG_TOKENS = ("EN",)
_ALL_LANG_TOKENS = tuple(sorted(scan.LANGUAGES.keys()))
_EXTRA_LANG_TOKENS = tuple(t for t in _ALL_LANG_TOKENS if t not in _PRIMARY_LANG_TOKENS)
_LANG_TAG_TO_TOKENS = {}
for _tok, _tag in scan.LANGUAGES.items():
    _LANG_TAG_TO_TOKENS.setdefault(_tag, []).append(_tok)


@lru_cache(maxsize=1)
def _read_set_sizes(path, stamp):
    raw = json.loads(path.read_bytes())
    sizes = {}
    for row in raw.get("data", ()):
        if not isinstance(row, dict) or not isinstance(row.get("code"), str) or row.get("isOnlineOnly"):
            continue
        vals = set()
        for key in ("baseSetSize", "totalSetSize"):
            v = row.get(key)
            if type(v) is int and 0 < v <= 9999:
                vals.add(v)
        if vals:
            sizes[row["code"].lower()] = tuple(sorted(vals))
    return sizes


def _set_sizes():
    """Read cached MTGJSON set card counts without making network requests."""
    path = precons._cache_dir() / "SetList.json"
    try:
        stat = path.stat()
        if 0 < stat.st_size <= precons.MAX_SETS_BYTES:
            return _read_set_sizes(path, (stat.st_mtime_ns, stat.st_size))
    except (KeyError, OSError, TypeError, ValueError):
        pass
    return {}


def warm():
    """Pre-load the cached MTGJSON set-size table without network requests; never raises."""
    try:
        return bool(_set_sizes())
    except Exception:  # noqa: BLE001 - best-effort warmup never breaks scans
        return False


def batch_ctc_logprob(log_probs, targets_list):
    """Vectorized exact CTC forward log-probability for a batch of label sequences."""
    import numpy as np

    count = len(targets_list)
    if count == 0:
        return np.array([], dtype=np.float64)
    steps = log_probs.shape[0]
    max_len = max((len(t) for t in targets_list), default=0)
    if max_len == 0 or steps == 0:
        return np.full(count, -1e9, dtype=np.float64)
    max_states = 2 * max_len + 1
    neg_inf = -1e18
    ext = np.zeros((count, max_states), dtype=np.int32)
    valid = np.zeros((count, max_states), dtype=bool)
    end1 = np.zeros(count, dtype=np.int32)
    end2 = np.zeros(count, dtype=np.int32)
    for k, target in enumerate(targets_list):
        length = len(target)
        if length == 0 or steps < length:
            continue
        states = 2 * length + 1
        valid[k, :states] = True
        for i, idx in enumerate(target):
            ext[k, 2 * i + 1] = idx
        end1[k] = states - 1
        end2[k] = max(0, states - 2)
    skip2 = np.zeros((count, max_states), dtype=bool)
    skip2[:, 2:] = (ext[:, 2:] != 0) & (ext[:, 2:] != ext[:, :-2]) & valid[:, 2:]

    dp = np.full((count, max_states), neg_inf, dtype=np.float64)
    dp[:, 0] = log_probs[0, 0]
    dp[:, 1] = np.where(valid[:, 1], log_probs[0, ext[:, 1]], neg_inf)

    def logadd(a, b):
        m = np.maximum(a, b)
        return np.where(m > neg_inf / 2, m + np.log1p(np.exp(-np.abs(a - b))), neg_inf)

    for t in range(1, steps):
        lp = log_probs[t]
        prev = dp
        s1 = np.full((count, max_states), neg_inf, dtype=np.float64)
        s1[:, 1:] = dp[:, :-1]
        prev = logadd(prev, s1)
        s2 = np.full((count, max_states), neg_inf, dtype=np.float64)
        s2[:, 2:] = np.where(skip2[:, 2:], dp[:, :-2], neg_inf)
        prev = logadd(prev, s2)
        dp = np.where(valid & (prev > neg_inf / 2), prev + lp[ext], neg_inf)

    rows = np.arange(count)
    return np.where(end1 > 0, logadd(dp[rows, end1], dp[rows, end2]), -1e9)


def _encode_strings(strings, char_to_idx):
    encoded = []
    for text in strings:
        if all(ch in char_to_idx for ch in text):
            encoded.append(tuple(char_to_idx[ch] for ch in text))
    return encoded


def _number_strings(code_prt, num_prt, sizes):
    digits = "".join(ch for ch in num_prt if ch.isdigit())
    suffix = num_prt[len(digits):].upper()
    cands = set()
    if digits:
        forms = {digits.zfill(4) + suffix, digits.zfill(3) + suffix, num_prt.upper()}
        for nf in forms:
            cands.add(nf)
            for rarity in RARITY_PREFIXES:
                cands.add(f"{rarity} {nf}")
                cands.add(f"{rarity}{nf}")
                cands.add(f"{nf} {rarity}")
        if not suffix:
            num_val = int(digits)
            for total in sizes.get(code_prt, ()):
                if num_val <= total:
                    tot_str = str(total).zfill(3) if total >= 100 else str(total)
                    for nf in (digits.zfill(3), digits.lstrip("0") or "0"):
                        cands.add(f"{nf}/{tot_str}")
                        for rarity in ("C", "U", "R", "M"):
                            cands.add(f"{nf}/{tot_str} {rarity}")
    else:
        cands.add(num_prt.upper())
    return cands


def _build_rows(paper, registry, char_to_idx, lang_tokens, sizes):
    rows = []
    seen_printed = set()
    for (set_code, number), _ in paper.items():
        words, f_num = scan_set_model.footer_identity((set_code, number), registry or {})
        f_num = re.sub(r"^0+(?=\d)", "", f_num.lower())
        for p_code in tuple(dict.fromkeys(w.lower() for w in words if w)):
            key = (p_code, f_num)
            if key in seen_printed:
                continue
            seen_printed.add(key)
            num_idxs = _encode_strings(_number_strings(p_code, f_num, sizes), char_to_idx)
            if not num_idxs:
                continue
            code_by_lang = {}
            for lang_tok in lang_tokens:
                lang_tag = scan.LANGUAGES[lang_tok]
                strs = [f"{p_code.upper()}{sep}{lang_tok}" for sep in SEPS_CODE]
                idxs = _encode_strings(strs, char_to_idx)
                if idxs:
                    code_by_lang.setdefault(lang_tag, []).extend(idxs)
            if code_by_lang:
                rows.append((key, num_idxs, code_by_lang))
    return rows


def _score_pass(code_lps, num_lps, rows):
    import numpy as np

    u_codes, u_cm, u_nums, u_nm = [], {}, [], {}
    meta = []
    for key, num_idxs, code_by_lang in rows:
        ni = []
        for t in num_idxs:
            if t not in u_nm:
                u_nm[t] = len(u_nums)
                u_nums.append(t)
            ni.append(u_nm[t])
        ci_by_lang = {}
        for lang_tag, c_idxs in code_by_lang.items():
            ci = []
            for t in c_idxs:
                if t not in u_cm:
                    u_cm[t] = len(u_codes)
                    u_codes.append(t)
                ci.append(u_cm[t])
            ci_by_lang[lang_tag] = ci
        meta.append((key, ci_by_lang, ni))
    if not u_codes or not u_nums:
        return {}
    cb = np.max([batch_ctc_logprob(lp, u_codes) for lp in code_lps], axis=0)
    nb = np.max([batch_ctc_logprob(lp, u_nums) for lp in num_lps], axis=0)
    by_key = {}
    for key, ci_by_lang, ni in meta:
        bn = float(nb[ni].max())
        best_c, best_lang = -1e9, ""
        for lang_tag, ci in ci_by_lang.items():
            score_c = float(cb[ci].max())
            if score_c > best_c:
                best_c, best_lang = score_c, lang_tag
        tot = best_c + bn
        if key not in by_key or tot > by_key[key][0]:
            by_key[key] = (tot, best_c, bn, best_lang)
    return by_key


def score_logprobs(code_lps, num_lps, alphabet, paper, registry=None, *, hint_language="", set_sizes=None):
    """Score candidate paper printings from CTC log-probability matrices."""
    if not code_lps or not num_lps or not paper or not alphabet:
        return None
    char_to_idx = {ch: i for i, ch in enumerate(alphabet)}
    sizes = _set_sizes() if set_sizes is None else set_sizes
    fast_langs = list(_PRIMARY_LANG_TOKENS)
    if hint_language and hint_language in _LANG_TAG_TO_TOKENS:
        for tok in _LANG_TAG_TO_TOKENS[hint_language]:
            if tok not in fast_langs:
                fast_langs.append(tok)
    rows = _build_rows(paper, registry, char_to_idx, tuple(fast_langs), sizes)
    if not rows:
        return None
    by_key = _score_pass(code_lps, num_lps, rows)
    if not by_key:
        return None
    best_code_lp = max(v[1] for v in by_key.values())
    if best_code_lp < CODE_LP_FLOOR:
        remaining = tuple(t for t in _ALL_LANG_TOKENS if t not in fast_langs)
        if remaining:
            extra_rows = _build_rows(paper, registry, char_to_idx, remaining, sizes)
            extra_by_key = _score_pass(code_lps, num_lps, extra_rows) if extra_rows else {}
            for key, val in extra_by_key.items():
                if key not in by_key or val[0] > by_key[key][0]:
                    by_key[key] = val

    ranked = sorted(by_key.items(), key=lambda kv: kv[1][0], reverse=True)
    top_key, (top_tot, top_code, top_num, top_lang) = ranked[0]
    second_tot = ranked[1][1][0] if len(ranked) > 1 else -1e9
    margin = top_tot - second_tot
    accepted = (
        top_code >= CODE_LP_FLOOR
        and top_num >= NUM_LP_FLOOR
        and top_tot >= SINGLE_TOT_FLOOR
        and margin >= SINGLE_MARGIN
    )
    return {
        "top1": top_key,
        "language": top_lang,
        "tot": top_tot,
        "code_lp": top_code,
        "num_lp": top_num,
        "margin": margin,
        "accepted": accepted,
        "by_key": by_key,
    }


def aggregate_burst_ctc(first_ctc, second_ctc):
    """Aggregate 1 or 2 single-frame CTC results under hardened burst gates."""
    frames = [f for f in (first_ctc, second_ctc) if f and f.get("by_key")]
    if not frames:
        return None
    if len(frames) == 1:
        f = frames[0]
        return {
            "top1": f["top1"],
            "language": f["language"],
            "score": f["tot"],
            "margin": f["margin"],
            "code_lp": f["code_lp"],
            "num_lp": f["num_lp"],
            "accepted": f["accepted"],
            "sharp_count": 1 if f["tot"] >= SHARP_TOT_FLOOR else 0,
        }
    common_keys = set(frames[0]["by_key"]).intersection(frames[1]["by_key"])
    if not common_keys:
        return None
    sharp = [f for f in frames if f["tot"] >= SHARP_TOT_FLOOR]
    pool = sharp if sharp else frames
    summed = sorted(
        ((k, sum(f["by_key"][k][0] for f in pool)) for k in common_keys),
        key=lambda kv: kv[1],
        reverse=True,
    )
    top_key, top_score = summed[0]
    second_score = summed[1][1] if len(summed) > 1 else -1e9
    margin = top_score - second_score
    best_frame = max(pool, key=lambda f: f["by_key"][top_key][0])
    _, best_code, best_num, best_lang = best_frame["by_key"][top_key]
    if len(sharp) == 2:
        # Both sharp frames must also agree on language if both passed the code floor.
        langs = {f["by_key"][top_key][3] for f in sharp if f["by_key"][top_key][1] >= CODE_LP_FLOOR}
        lang_ok = len(langs) <= 1
        gate = margin >= TWO_SHARP_MARGIN and lang_ok
    elif len(sharp) == 1:
        gate = top_score >= SINGLE_TOT_FLOOR and margin >= SINGLE_MARGIN
    else:
        gate = top_score >= JOINT_TOT_FLOOR and margin >= JOINT_MARGIN
    accepted = bool(gate and best_code >= CODE_LP_FLOOR and best_num >= NUM_LP_FLOOR)
    return {
        "top1": top_key,
        "language": best_lang,
        "score": top_score,
        "margin": margin,
        "code_lp": best_code,
        "num_lp": best_num,
        "accepted": accepted,
        "sharp_count": len(sharp),
    }


def _greedy_decode(log_probs, alphabet):
    import numpy as np

    chars = []
    last = 0
    for idx in np.argmax(log_probs, axis=1):
        idx = int(idx)
        if idx and idx != last and idx < len(alphabet):
            chars.append(alphabet[idx])
        last = idx
    return "".join(chars)


def score_printings_ctc(photo, corners, paper, registry=None, *, reader=None, hint_language=""):
    """Run constrained BGR CTC over PP-OCRv5 on a single photo; returns None if unavailable."""
    if (not corners or not paper or not isinstance(photo, bytes)
            or not 0 < len(photo) <= MAX_IMAGE or accessory_fetch.sniff(photo) not in ("jpg", "png")):
        return None
    from . import scan_collector_line, scan_field_reader

    if reader is None:
        reader = scan_collector_line.get_reader()
    if reader is None:
        return None
    try:
        import cv2 as cv
        import numpy as np
    except (ImportError, OSError):
        return None
    try:
        image = scan_field_reader._decode_bgr(photo, cv, np)
        if image is None:
            return None
        _, lines = scan_field_reader.located_lines(image, corners)
        if "code" not in lines or "number" not in lines:
            return None
        with scan_collector_line._model_lock:
            code_lps = reader.read_logprobs(lines["code"][0])
            num_lps = reader.read_logprobs(lines["number"][0])
    except Exception:  # optional ONNX / OpenCV failure degrades cleanly to fallback OCR
        return None
    result = score_logprobs(code_lps, num_lps, reader.alphabet, paper, registry, hint_language=hint_language)
    if result is not None:
        result["code_quad"] = lines["code"][1]
        result["code_text"] = _greedy_decode(code_lps[0], reader.alphabet)
    return result
