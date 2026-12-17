"""WearFlow 发给模型的业务提示词。每个函数对应一个步骤，输入图片由调用方按顺序提供。"""


def recognize_garments(max_candidates: int) -> str:
    """整张穿搭照 → 衣物清单。返回字段和定位框格式由 ai.recognize 校验。"""
    return (
        "Identify each visible garment in the photo, including worn clothes. Eligible categories "
        "are top, bottom and shoes. Treat a pair of shoes as one item. Skip accessories. "
        f"Return ONLY a JSON array of up to {max_candidates} objects; [] if none. Each object has "
        "audience (men/women/unisex or null). Use visible product labels or garment construction "
        "to suggest the intended clothing market. Do not infer it from the wearer or color. "
        "Use null when evidence is insufficient. Also return category (top/bottom/shoes), color, pattern, material (short Chinese strings; empty string "
        "when uncertain), and bbox [x_min,y_min,x_max,y_max] as integers normalized from 0 to 999."
    )


def extract_garment(category: str) -> str:
    """裁出的衣物区域 → 一张白底平铺单品图。"""
    pair = (" Show a matched left and right pair side by side, toes forward, no overlap. "
            "Both must have identical construction, laces, outsole thickness, color and detailing. "
            "Use the clearer shoe to reconstruct occluded details of its mirror counterpart."
            if category == "shoes" else "")
    return (
        f"Extract only the centered {category} garment (both shoes if a pair) from "
        "the reference photograph. Reproduce it as an isolated flat-lay product photograph "
        "on a solid white background. Preserve its real color, pattern, silhouette, fabric "
        "details and proportions. Include the entire outline with a clear white margin, no cast shadow, "
        "halo or clipped cuffs. Remove the person, hanger, unrelated clothes and surroundings." + pair
    )


def try_on(slots: list[str], *, garment_sheet: bool) -> str:
    """第 1 张是固定模特照，其余是按 slots 排序的衣物照或一张带标签的拼图。"""
    pair = (" Both shoes must match each other and the reference in color, sole, seams, "
            "toe shape and lacing. Keep both feet at their original positions and angles."
            if "shoes" in slots else "")
    if garment_sheet:
        bindings = "Image 2 is a garment sheet, left to right: TOP, BOTTOM, SHOES. Use each labeled garment."
    else:
        bindings = " ".join(f"Image {n} supplies the {slot}." for n, slot in enumerate(slots, 2))
    return (
        f"Edit image 1, the full-length model photograph. {bindings} Replace only these slots: "
        + ", ".join(slots) + ". Keep clothing in every unselected slot, "
        "identity, face, age, body proportions, pose, framing, hair, background and light identical "
        "to image 1. Preserve each garment's exact pattern, color, cut and footwear shape, fitted "
        "naturally to the model. Output one realistic full-body photograph, head to toe. No labels or panels." + pair
    )


def model_reference(subject: str) -> str:
    """人物描述 → 固定全身参考照。仅预制模特时使用。"""
    return (
        f"服装目录的逼真摄影。{subject}，穿合身素色浅灰短袖T恤、深蓝长裤、白色平底鞋。"
        "在统一暖灰色摄影棚自然站立，正面朝镜头，手臂与躯干稍有间隙，光线均匀。"
        "竖幅全身照片，完整保留头部和两只鞋子，背景留少量空白，无道具、无文字。"
    )
