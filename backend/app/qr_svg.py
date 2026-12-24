"""
ScholarPilot 纯 Python 零依赖二维码（SVG）生成模块
严格实现 ISO/IEC 18004 Byte 模式（版本 1~6，优先 M 级容错、超长时降级 L 级容错，最大支持 134 UTF-8 字节），
可直接为局域网与 Cloudflare Tunnel 网址生成清晰锐利的矢量二维码，无需额外安装 C 盘或第三方库。
"""

# GF(256) 伽罗瓦域指数表与对数表（本原多项式 x^8 + x^4 + x^3 + x^2 + 1，即 0x11D）
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256


def _init_gf_tables() -> None:
    """初始化 GF(256) 对数与反对数查表，用于快速计算 Reed-Solomon 纠错码。"""
    val = 1
    for i in range(255):
        _GF_EXP[i] = val
        _GF_LOG[val] = i
        val <<= 1
        if val & 0x100:
            val ^= 0x11D
    # 复制一遍方便模 255 查表时省去取余判断
    for i in range(255, 512):
        _GF_EXP[i] = _GF_EXP[i - 255]


_init_gf_tables()


def _gf_mul(a: int, b: int) -> int:
    """GF(256) 有限域乘法。"""
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    """生成指定阶数的 Reed-Solomon 生成多项式系数（降幂排列，首项恒为 1）。"""
    poly = [1]
    for i in range(degree):
        # 逐项乘以 (x - α^i)，在 GF(256) 下减法等同异或
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            next_poly[j] ^= coef
            next_poly[j + 1] ^= _gf_mul(coef, root)
        poly = next_poly
    return poly


def rs_encode(data_bytes: list[int], ec_len: int) -> list[int]:
    """计算一组数据码字的 Reed-Solomon 纠错码字列表。"""
    gen = _rs_generator_poly(ec_len)
    # 模拟多项式长除法求余数
    buf = list(data_bytes) + [0] * ec_len
    for i in range(len(data_bytes)):
        factor = buf[i]
        if factor != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], factor)
    return buf[len(data_bytes) :]


# ISO/IEC 18004 版本 1~6 容量与分块参数表：
# (version, ecl_bits, max_payload_bytes, num_blocks, data_per_block, ec_per_block)
# 注：M 级容错指示位为 0b00，L 级容错指示位为 0b01
_VERSION_SPECS: list[tuple[int, int, int, int, int, int]] = [
    (1, 0b00, 14, 1, 16, 10),
    (2, 0b00, 26, 1, 28, 16),
    (3, 0b00, 42, 1, 44, 26),
    (4, 0b00, 62, 2, 32, 18),
    (5, 0b00, 84, 2, 43, 24),
    (6, 0b00, 106, 4, 27, 16),
    (6, 0b01, 134, 2, 68, 18),
]


def _select_spec(payload_len: int) -> tuple[int, int, int, int, int, int]:
    """根据 UTF-8 字节长度自动挑选最小可用二维码版本与容错规格。"""
    for spec in _VERSION_SPECS:
        if payload_len <= spec[2]:
            return spec
    raise ValueError(f"二维码内容过长（{payload_len} 字节），当前支持最多 134 字节")


def _build_codewords(payload: bytes, spec: tuple[int, int, int, int, int, int]) -> list[int]:
    """将输入字节流编码为数据码字 + RS 纠错码字并完成标准块间交织。"""
    _ver, _ecl, _max_bytes, num_blocks, data_per_block, ec_per_block = spec
    total_data_codewords = num_blocks * data_per_block

    # 1. 组装比特流：4 位模式指示（0100 = Byte 模式）+ 8 位字节长度 + 原始字节
    bits: list[int] = []

    def append_bits(value: int, bit_len: int) -> None:
        for shift in range(bit_len - 1, -1, -1):
            bits.append((value >> shift) & 1)

    append_bits(0b0100, 4)
    append_bits(len(payload), 8)
    for b in payload:
        append_bits(b, 8)

    # 2. 补充最多 4 个 0 终止符，并对齐到整字节边界
    max_data_bits = total_data_codewords * 8
    terminator_len = min(4, max_data_bits - len(bits))
    bits.extend([0] * terminator_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    # 3. 转换为字节，若不足总数据码字数则交替填充 0xEC 与 0x11
    data_cw: list[int] = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for j in range(8):
            byte_val = (byte_val << 1) | bits[i + j]
        data_cw.append(byte_val)

    pad_idx = 0
    while len(data_cw) < total_data_codewords:
        data_cw.append(0xEC if pad_idx % 2 == 0 else 0x11)
        pad_idx += 1

    # 4. 分块计算 Reed-Solomon 纠错码字
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    for blk in range(num_blocks):
        start = blk * data_per_block
        chunk = data_cw[start : start + data_per_block]
        data_blocks.append(chunk)
        ec_blocks.append(rs_encode(chunk, ec_per_block))

    # 5. 先按列交织所有数据码字，再按列交织所有纠错码字
    interleaved: list[int] = []
    for i in range(data_per_block):
        for blk in range(num_blocks):
            interleaved.append(data_blocks[blk][i])
    for i in range(ec_per_block):
        for blk in range(num_blocks):
            interleaved.append(ec_blocks[blk][i])
    return interleaved


def _place_finder_and_separator(
    matrix: list[list[bool]], is_func: list[list[bool]], top: int, left: int
) -> None:
    """放置 7×7 定位回字图形及其外围 1 格白边隔离区。"""
    n = len(matrix)
    for dr in range(-1, 8):
        for dc in range(-1, 8):
            r, c = top + dr, left + dc
            if not (0 <= r < n and 0 <= c < n):
                continue
            is_func[r][c] = True
            # 外围 1 格隔离区统一为白（False）
            if dr == -1 or dr == 7 or dc == -1 or dc == 7:
                matrix[r][c] = False
            # 7×7 外框、内部 3×3 实心块为黑（True），中间环为白
            elif dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                matrix[r][c] = True
            else:
                matrix[r][c] = False


def _place_alignment(matrix: list[list[bool]], is_func: list[list[bool]], cr: int, cc: int) -> None:
    """在版本 2~6 的右下角放置 5×5 对齐图形。"""
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            r, c = cr + dr, cc + dc
            is_func[r][c] = True
            matrix[r][c] = abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)


def _format_bits(ecl_bits: int, mask_id: int) -> int:
    """计算 15 位格式信息（5 位容错+掩码标志 + 10 位 BCH(15,5) 校验码，并异或 0x5412）。"""
    data5 = (ecl_bits << 3) | mask_id
    rem = data5 << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data5 << 10) | rem) ^ 0x5412


def _write_format_info(matrix: list[list[bool]], is_func: list[list[bool]], ecl_bits: int, mask_id: int) -> None:
    """将 15 位格式信息写入左上角与左下/右上两条标准校验条。"""
    n = len(matrix)
    fmt = _format_bits(ecl_bits, mask_id)

    def bit(pos: int) -> bool:
        return bool((fmt >> pos) & 1)

    # 第一条：围绕左上角定位图形
    coords1 = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    # 第二条：左下角竖条 + 右上角横条
    coords2 = [
        (n - 1, 8), (n - 2, 8), (n - 3, 8), (n - 4, 8), (n - 5, 8), (n - 6, 8), (n - 7, 8),
        (8, n - 8), (8, n - 7), (8, n - 6), (8, n - 5), (8, n - 4), (8, n - 3), (8, n - 2), (8, n - 1),
    ]

    for idx in range(15):
        val = bit(14 - idx)
        r1, c1 = coords1[idx]
        r2, c2 = coords2[idx]
        is_func[r1][c1] = True
        is_func[r2][c2] = True
        matrix[r1][c1] = val
        matrix[r2][c2] = val


def _mask_condition(mask_id: int, r: int, c: int) -> bool:
    """ISO/IEC 18004 标准 8 种掩码反转判据。"""
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty_score(matrix: list[list[bool]]) -> int:
    """计算二维码矩阵的 4 项视觉惩罚分，分数越低越利于手机摄像头快速识别。"""
    n = len(matrix)
    penalty = 0

    # 规则 1：同色连续 5 格及以上（横向与纵向）
    for r in range(n):
        run_color = matrix[r][0]
        run_len = 1
        for c in range(1, n):
            if matrix[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = matrix[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(n):
        run_color = matrix[0][c]
        run_len = 1
        for r in range(1, n):
            if matrix[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = matrix[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # 规则 2：2×2 同色小方块
    for r in range(n - 1):
        for c in range(n - 1):
            v = matrix[r][c]
            if matrix[r][c + 1] == v and matrix[r + 1][c] == v and matrix[r + 1][c + 1] == v:
                penalty += 3

    # 规则 3：近似定位图形的 1:1:3:1:1 黑白比例序列
    p1 = (True, False, True, True, True, False, True, False, False, False, False)
    p2 = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(n):
        row = matrix[r]
        for c in range(n - 10):
            seg = tuple(row[c : c + 11])
            if seg == p1 or seg == p2:
                penalty += 40
    for c in range(n):
        for r in range(n - 10):
            seg = tuple(matrix[r + k][c] for k in range(11))
            if seg == p1 or seg == p2:
                penalty += 40

    # 规则 4：黑色模块占比偏离 50% 的程度
    dark_count = sum(1 for r in range(n) for c in range(n) if matrix[r][c])
    percent = (dark_count * 100) // (n * n)
    prev5 = abs(percent - (percent % 5) - 50) // 5
    next5 = abs(percent + (5 - (percent % 5)) - 50) // 5
    penalty += min(prev5, next5) * 10
    return penalty


def build_qr_matrix(text: str) -> list[list[bool]]:
    """根据输入文本构建完整的二维码布尔矩阵（True=黑格，False=白格）。"""
    payload = text.encode("utf-8")
    spec = _select_spec(len(payload))
    version, ecl_bits = spec[0], spec[1]
    codewords = _build_codewords(payload, spec)

    n = 17 + 4 * version
    matrix = [[False] * n for _ in range(n)]
    is_func = [[False] * n for _ in range(n)]

    # 1. 放置三个角的定位图形及隔离白边
    _place_finder_and_separator(matrix, is_func, 0, 0)
    _place_finder_and_separator(matrix, is_func, 0, n - 7)
    _place_finder_and_separator(matrix, is_func, n - 7, 0)

    # 2. 放置第 6 行和第 6 列的黑白交替定时线
    for i in range(8, n - 8):
        val = i % 2 == 0
        is_func[6][i] = True
        matrix[6][i] = val
        is_func[i][6] = True
        matrix[i][6] = val

    # 3. 版本 2~6 需在右下角放置一个 5×5 对齐图形
    if version >= 2:
        _place_alignment(matrix, is_func, n - 7, n - 7)

    # 4. 固定暗点与预留格式信息占位区（防止数据比特误填入格式区）
    is_func[4 * version + 9][8] = True
    matrix[4 * version + 9][8] = True
    _write_format_info(matrix, is_func, ecl_bits, 0)

    # 5. 将交织后的码字按之字形从右下角向左上角填入非功能区模块
    all_bits: list[bool] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            all_bits.append(bool((cw >> shift) & 1))

    bit_idx = 0
    upward = True
    col = n - 1
    while col > 0:
        # 第 6 列是垂直定时线，按标准必须整列跳过
        if col == 6:
            col -= 1
        row_range = range(n - 1, -1, -1) if upward else range(n)
        for r in row_range:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    if bit_idx < len(all_bits):
                        matrix[r][c] = all_bits[bit_idx]
                        bit_idx += 1
                    else:
                        matrix[r][c] = False
        upward = not upward
        col -= 2

    # 6. 试算 8 种标准掩码，挑选惩罚分最低的方案并写入对应格式信息
    best_matrix: list[list[bool]] | None = None
    best_score = 10**9
    for mask_id in range(8):
        cand = [row[:] for row in matrix]
        for r in range(n):
            for c in range(n):
                if not is_func[r][c] and _mask_condition(mask_id, r, c):
                    cand[r][c] = not cand[r][c]
        _write_format_info(cand, is_func, ecl_bits, mask_id)
        score = _penalty_score(cand)
        if score < best_score:
            best_score = score
            best_matrix = cand

    assert best_matrix is not None
    return best_matrix


def generate_qr_svg(text: str, quiet_zone: int = 4) -> str:
    """将文本编码为带 4 格白色静区的紧凑矢量 SVG 字符串，供前端直接内联展示。"""
    matrix = build_qr_matrix(text)
    n = len(matrix)
    total = n + quiet_zone * 2

    # 把所有黑格合并进单条 <path> 指令，既减小体积又消除像素缝隙
    paths: list[str] = []
    for r in range(n):
        for c in range(n):
            if matrix[r][c]:
                paths.append(f"M{c + quiet_zone},{r + quiet_zone}h1v1h-1z")

    path_d = "".join(paths)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'shape-rendering="crispEdges" role="img" aria-label="手机扫码访问二维码">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<path d="{path_d}" fill="#0f172a"/>'
        f"</svg>"
    )
