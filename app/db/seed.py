from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import utcnow
from app.models import (
    Achievement,
    AuditStatus,
    CapabilityCard,
    CodeDict,
    Demand,
    DemandStatus,
    Dispatch,
    DispatchStatus,
    Docking,
    DockingLog,
    DockingMessage,
    DockingStatus,
    Enterprise,
    Notification,
    Role,
    Team,
    User,
    VerificationStatus,
)
from app.services import dispatch_engine

DISCIPLINES = [
    ("DISC-JX", "机械", ["机械", "机床", "数控", "机器人", "零部件", "冲压", "铸造", "焊接", "夹具"], 10),
    ("DISC-NY", "能源动力", ["能源", "热泵", "储能", "供热", "余热", "能耗", "锅炉", "制冷"], 20),
    ("DISC-JZ", "建筑", ["建筑", "装配式", "BIM", "施工", "混凝土", "结构", "检测", "监理"], 30),
    ("DISC-DQ", "电气", ["电气", "电机", "自动化", "产线", "工控", "变频", "配电", "PLC"], 40),
    ("DISC-CL", "材料", ["材料", "复合材料", "金属", "表面处理", "热处理", "金相", "焊接", "铸造"], 50),
    ("DISC-JSJ", "计算机", ["计算机", "软件", "视觉", "数据", "算法", "平台", "小程序", "VR", "人工智能"], 60),
    ("DISC-HJ", "环境", ["环境", "水处理", "固废", "监测", "环保", "污水", "大气", "碳"], 70),
]

INDUSTRIES = [
    ("IND-ZZ", "智能制造", ["智能制造", "装备", "产线", "工业", "自动化", "机器人"], 10),
    ("IND-XX", "信息技术", ["信息技术", "软件", "数据", "平台", "算法", "视觉"], 20),
    ("IND-XC", "新材料", ["新材料", "材料", "复合材料", "金属", "表面"], 30),
    ("IND-JN", "节能环保", ["节能", "环保", "能耗", "余热", "水处理", "固废"], 40),
]

SHORT = {
    "DISC-JX": "JX",
    "DISC-NY": "NY",
    "DISC-JZ": "JZ",
    "DISC-DQ": "DQ",
    "DISC-CL": "CL",
    "DISC-JSJ": "JSJ",
    "DISC-HJ": "HJ",
}
IND_SHORT = {"IND-ZZ": "ZZ", "IND-XX": "XX", "IND-XC": "XC", "IND-JN": "JN"}


def seed_codes(db: Session) -> None:
    if db.query(CodeDict).count() > 0:
        # 兼容早期种子：学科门类行的 discipline_code 补成自身，方便统一归一
        changed = False
        for item in (
            db.query(CodeDict)
            .filter(
                CodeDict.dimension == "discipline",
                (CodeDict.discipline_code.is_(None)) | (CodeDict.discipline_code == ""),
            )
            .all()
        ):
            item.discipline_code = item.code
            changed = True
        if changed:
            db.commit()
        return
    discipline_map: dict[str, CodeDict] = {}
    for code, name, keywords, order in DISCIPLINES:
        item = CodeDict(
            code=code,
            name=name,
            dimension="discipline",
            discipline_code=code,
            keywords=keywords,
            description=f"{name}学科门类",
            sort_order=order,
        )
        db.add(item)
        discipline_map[code] = item
    industry_map: dict[str, CodeDict] = {}
    for code, name, keywords, order in INDUSTRIES:
        item = CodeDict(
            code=code,
            name=name,
            dimension="industry",
            keywords=keywords,
            description=f"浑南区主导产业：{name}",
            sort_order=order,
        )
        db.add(item)
        industry_map[code] = item
    db.flush()

    for d_code, d_name, d_keywords, d_order in DISCIPLINES:
        for i_code, i_name, i_keywords, i_order in INDUSTRIES:
            cross_code = f"{SHORT[d_code]}-{IND_SHORT[i_code]}"
            db.add(
                CodeDict(
                    code=cross_code,
                    name=f"{d_name} · {i_name}",
                    dimension="cross",
                    parent_code=d_code,
                    discipline_code=d_code,
                    industry_code=i_code,
                    keywords=list(dict.fromkeys(d_keywords + i_keywords)),
                    description=f"{d_name}学科与{i_name}产业交叉",
                    sort_order=d_order * 100 + i_order,
                )
            )
    db.commit()


def _admin(db: Session) -> User:
    admin = db.query(User).filter(User.phone == settings.SEED_ADMIN_PHONE).first()
    if admin:
        return admin
    admin = User(
        phone=settings.SEED_ADMIN_PHONE,
        password_hash=hash_password(settings.SEED_ADMIN_PASSWORD),
        name="科技园管理员",
        role=Role.ADMIN.value,
        org_name="沈阳城市建设学院大学科技园",
        org_type="科技园",
        verification_status=VerificationStatus.VERIFIED.value,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def _user(
    db: Session,
    phone: str,
    name: str,
    role: str,
    org_name: str,
    org_type: str,
    title: str = "",
) -> User:
    user = User(
        phone=phone,
        password_hash=hash_password(settings.SEED_DEMO_PASSWORD),
        name=name,
        role=role,
        org_name=org_name,
        org_type=org_type,
        title=title,
        verification_status=VerificationStatus.VERIFIED.value,
    )
    db.add(user)
    db.flush()
    return user


def _enterprise(
    db: Session,
    user: User,
    name: str,
    industry: str,
    credit_code: str,
    district: str = "浑南区",
    discipline_codes: list[str] | None = None,
    main_products: str = "",
    tech_directions: str = "",
) -> Enterprise:
    item = Enterprise(
        user_id=user.id,
        name=name,
        credit_code=credit_code,
        industry_code=industry,
        discipline_codes=discipline_codes or [],
        scale="中型",
        main_products=main_products,
        tech_directions=tech_directions,
        district=district,
        address="沈阳市浑南区",
        contact_name=user.name,
        contact_phone=user.phone,
        description=f"{name}，浑南区规上企业。",
        verified_at=utcnow(),
    )
    db.add(item)
    db.flush()
    return item


def _team(
    db: Session,
    user: User,
    name: str,
    school: str,
    college: str,
    leader: str,
    codes: list[str],
    intro: str,
    members: int = 8,
) -> Team:
    item = Team(
        user_id=user.id,
        name=name,
        school=school,
        college=college,
        leader=leader,
        member_count=members,
        member_titles="教授 1、副教授 2、讲师 2、研究生 3",
        intro=intro,
        discipline_codes=codes,
        verified_at=utcnow(),
    )
    db.add(item)
    db.flush()
    return item


def _card(
    db: Session,
    team: Team,
    title: str,
    codes: list[str],
    desc: str,
    metrics: list[dict],
    results: list[dict],
    undertaking: dict,
    equipment: str,
    contact: list[dict],
) -> CapabilityCard:
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes)).all()
    mapping = {row.code: row for row in rows}
    industry_codes = list(
        dict.fromkeys(mapping[code].industry_code for code in codes if code in mapping and mapping[code].industry_code)
    )
    card = CapabilityCard(
        team_id=team.id,
        title=title,
        discipline_codes=codes,
        industry_codes=industry_codes,
        capability_desc=desc,
        metrics=metrics,
        existing_results=results,
        undertaking=undertaking,
        equipment=equipment,
        contact=contact,
        keywords=f"{title} {desc} {' '.join(metric['name'] for metric in metrics)}",
        audit_status=AuditStatus.APPROVED.value,
    )
    db.add(card)
    db.flush()
    return card


def _doc(
    title: str,
    summary: str,
    org: str,
    field: str,
    budget: str,
    cycle: str,
    sections: list[tuple[str, str]],
    stats: list[tuple[str, str]],
    contacts: list[dict],
) -> dict:
    els: list[dict] = []
    y = 40
    for heading, body in sections:
        els.append(
            {
                "id": f"h{len(els)}",
                "type": "heading",
                "x": 0,
                "y": y,
                "w": 660,
                "h": 44,
                "size": 26,
                "weight": 700,
                "align": "left",
                "color": "#0D1A24",
                "text": heading,
            }
        )
        y += 60
        els.append(
            {
                "id": f"t{len(els)}",
                "type": "text",
                "x": 0,
                "y": y,
                "w": 660,
                "h": 96,
                "size": 14,
                "weight": 400,
                "align": "left",
                "color": "#33424F",
                "lh": 1.9,
                "text": body,
            }
        )
        y += 120
    for index, (num, label) in enumerate(stats):
        els.append(
            {
                "id": f"s{index}",
                "type": "stat",
                "x": 0 + (index % 3) * 230,
                "y": y,
                "w": 220,
                "h": 92,
                "num": num,
                "label": label,
                "size": 26,
                "color": "#0D1A24",
            }
        )
    return {
        "cover": "",
        "hero": {
            "title": title,
            "keys": summary,
            "org": org,
            "field": field,
            "budget": budget,
            "cycle": cycle,
        },
        "contacts": contacts,
        "els": els,
        "pageH": y + 160,
    }


def seed_demo(db: Session) -> None:
    if db.query(User).filter(User.phone == "13900000001").first():
        return

    # ---------- 企业池 ----------
    enterprise_specs = [
        ("13900000001", "陈一鸣", "沈阳盛京精工机械有限公司", "IND-ZZ", "91210112MA0P4X8T1A", ["JX-ZZ", "JSJ-ZZ"], "精密零部件、工装夹具、检测装备", "在线检测、AGV 调度、设备预测性维护"),
        ("13900000002", "李工", "沈阳华翔汽车零部件有限公司", "IND-ZZ", "91210112MA0P4X8T2B", ["JX-ZZ"], "汽车结构件、冲压件", "焊装视觉检测、尺寸测量"),
        ("13900000003", "周经理", "辽宁北方换热设备有限公司", "IND-JN", "91210112MA0P4X8T3C", ["JX-JN", "NY-JN"], "板式换热器、换热机组", "换热效率、能效诊断"),
        ("13900000004", "赵主管", "浑南智能仓储物流有限公司", "IND-XX", "91210112MA0P4X8T4D", ["JSJ-XX", "JX-XX"], "立体库、AGV、WMS", "多车调度、仓储仿真"),
        ("13900000005", "孙部长", "沈阳北方重工装备有限公司", "IND-ZZ", "91210112MA0P4X8T5E", ["JX-ZZ", "DQ-ZZ"], "重型装备、盾构机部件", "大型件测量、设备健康管理"),
    ]
    enterprises: list[Enterprise] = []
    for phone, name, org, industry, credit, codes, products, directions in enterprise_specs:
        user = _user(db, phone, name, Role.ENTERPRISE.value, org, "企业", "技术负责人")
        enterprises.append(
            _enterprise(db, user, org, industry, credit, "浑南区", codes, products, directions)
        )

    # ---------- 团队池 ----------
    team_specs = [
        (
            "13900000011",
            "王建国",
            "精测团队",
            "沈阳城市建设学院",
            "智能制造学院",
            ["JX-ZZ", "JX-XC", "JSJ-ZZ"],
            "面向汽车零部件与铸件产线的在线检测团队，长期做机器视觉、尺寸测量与产线集成。",
        ),
        (
            "13900000012",
            "刘敏",
            "智能建造团队",
            "沈阳城市建设学院",
            "土木工程学院",
            ["JZ-ZZ", "JZ-JN"],
            "装配式建筑与 BIM 参数化方向，完成过 12 个构件厂的数字化出图项目。",
        ),
        (
            "13900000013",
            "张启明",
            "工业视觉团队",
            "东北大学",
            "信息科学与工程学院",
            ["JSJ-ZZ", "JSJ-XX", "JX-ZZ"],
            "工业缺陷检测与小样本学习，具备边缘部署和产线光源设计能力。",
        ),
        (
            "13900000014",
            "高志远",
            "机器人团队",
            "沈阳建筑大学",
            "机械工程学院",
            ["JX-ZZ", "DQ-ZZ"],
            "移动机器人与多机调度，做过立体库 AGV 路径规划与调度仿真。",
        ),
        (
            "13900000015",
            "马丽",
            "材料检测团队",
            "沈阳理工大学",
            "材料科学与工程学院",
            ["CL-XC", "CL-JZ"],
            "金属材料焊接工艺、失效分析与无损检测，拥有金相与力学试验设备。",
        ),
        (
            "13900000016",
            "韩冬",
            "热能团队",
            "沈阳化工大学",
            "能源与动力工程学院",
            ["NY-JN", "NY-ZZ"],
            "工业余热回收、换热网络优化与能耗诊断，服务过 20 余家供热企业。",
        ),
        (
            "13900000017",
            "徐涛",
            "自动化团队",
            "沈阳工业大学",
            "电气工程学院",
            ["DQ-ZZ", "JX-ZZ"],
            "产线电气改造、PLC 控制与设备数据采集，能承接驻场实施。",
        ),
        (
            "13900000018",
            "宋佳",
            "数据平台团队",
            "沈阳城市建设学院",
            "计算机学院",
            ["JSJ-XX", "JSJ-ZZ"],
            "工业数据平台、OEE 看板与小程序开发，擅长多源设备数据接入。",
        ),
    ]
    teams: list[Team] = []
    for phone, leader, name, school, college, codes, intro in team_specs:
        user = _user(db, phone, leader, Role.TEAM.value, school, "高校", "团队负责人")
        teams.append(_team(db, user, name, school, college, leader, codes, intro))

    contact = [{"label": "电话", "value": "138-0000-0000"}, {"label": "邮箱", "value": "team@example.edu.cn"}]
    _card(
        db,
        teams[0],
        "铸件表面缺陷视觉检测与产线集成",
        ["JX-ZZ", "JX-XC", "JSJ-ZZ"],
        "面向打磨线终检的机器视觉检测，包含光源设计、缺陷标注、模型训练、边缘部署与产线 PLC 联动。",
        [
            {"name": "重复检测精度", "value": 0.02, "unit": "mm", "direction": "lower", "note": "标准件实测"},
            {"name": "单件检测节拍", "value": 3.0, "unit": "秒", "direction": "lower", "note": "含上下料"},
            {"name": "缺陷识别率", "value": 99.2, "unit": "%", "direction": "higher", "note": "自建数据集"},
        ],
        [
            {"name": "铸件表面缺陷检测系统", "type": "软件", "status": "可转化", "note": "已在 2 条产线运行"},
            {"name": "一种多角度环形光源装置", "type": "专利", "status": "已授权", "note": "实用新型"},
        ],
        {
            "cycle_days_max": 90,
            "person_months": 18,
            "onsite": True,
            "fee_mode": "按项目 + 年度维护",
            "budget_min": 10,
            "budget_max": 40,
            "delivery_forms": ["软硬件一体", "现场实施"],
        },
        "海康工业相机、Basler ace、六轴机械臂实验台",
        contact,
    )
    _card(
        db,
        teams[1],
        "装配式构件 BIM 参数化出图",
        ["JZ-ZZ", "JZ-JN"],
        "基于 Revit/Dynamo 的装配式构件参数化建模与出图，覆盖叠合板、楼梯、阳台板等 12 类构件。",
        [
            {"name": "单构件出图时间", "value": 15, "unit": "分钟", "direction": "lower"},
            {"name": "构件类型覆盖", "value": 12, "unit": "类", "direction": "higher"},
        ],
        [
            {"name": "装配式构件 BIM 出图工具", "type": "软件", "status": "可转化", "note": "已授权 3 家构件厂"},
            {"name": "叠合板参数化设计方法", "type": "论文", "status": "已发表", "note": "中文核心"},
        ],
        {
            "cycle_days_max": 60,
            "person_months": 10,
            "onsite": False,
            "fee_mode": "按次服务",
            "budget_min": 5,
            "budget_max": 20,
            "delivery_forms": ["软件工具", "远程支持"],
        },
        "Revit 工作站 12 台、3D 打印机",
        contact,
    )
    _card(
        db,
        teams[2],
        "工业缺陷检测与小样本学习",
        ["JSJ-ZZ", "JSJ-XX", "JX-ZZ"],
        "面向铸件、焊缝、织物表面的缺陷检测，擅长小样本迁移学习与边缘端轻量化部署。",
        [
            {"name": "最小可检缺陷", "value": 0.2, "unit": "mm", "direction": "lower"},
            {"name": "漏检率", "value": 2.0, "unit": "%", "direction": "lower"},
            {"name": "模型推理速度", "value": 30, "unit": "fps", "direction": "higher"},
        ],
        [
            {"name": "小样本工业缺陷检测算法", "type": "论文", "status": "已发表", "note": "SCI 二区"},
            {"name": "边缘检测一体机", "type": "样机", "status": "可转化", "note": "Jetson 平台"},
        ],
        {
            "cycle_days_max": 75,
            "person_months": 14,
            "onsite": True,
            "fee_mode": "联合开发",
            "budget_min": 8,
            "budget_max": 35,
            "delivery_forms": ["算法授权", "联合开发"],
        },
        "Jetson AGX Orin、工业相机、光学平台",
        contact,
    )
    _card(
        db,
        teams[3],
        "立体库 AGV 多车调度与仿真",
        ["JX-ZZ", "DQ-ZZ"],
        "面向 10–50 台 AGV 的混合调度，包含地图建模、任务分配、避障与拥堵疏导，可在仿真环境先行验证。",
        [
            {"name": "调度 AGV 规模", "value": 50, "unit": "台", "direction": "higher"},
            {"name": "平均等待时间", "value": 2.0, "unit": "分钟", "direction": "lower"},
            {"name": "路径规划响应", "value": 200, "unit": "ms", "direction": "lower"},
        ],
        [
            {"name": "AGV 多车调度仿真平台", "type": "软件", "status": "可转化", "note": "已用于 2 个立体库"},
            {"name": "一种 AGV 拥堵疏导方法", "type": "专利", "status": "实审中", "note": "发明专利"},
        ],
        {
            "cycle_days_max": 120,
            "person_months": 24,
            "onsite": True,
            "fee_mode": "按项目",
            "budget_min": 20,
            "budget_max": 60,
            "delivery_forms": ["算法 + 现场调试"],
        },
        "AGV 实验车 6 台、Motion Capture 场地",
        contact,
    )
    _card(
        db,
        teams[4],
        "金属焊接工艺与失效分析",
        ["CL-XC", "CL-JZ"],
        "薄板焊接变形控制、气孔率优化与焊接接头失效分析，可提供工艺窗口试验与金相检测。",
        [
            {"name": "焊接变形量", "value": 0.5, "unit": "mm", "direction": "lower"},
            {"name": "气孔率", "value": 1.0, "unit": "%", "direction": "lower"},
        ],
        [
            {"name": "板式换热器焊接工艺包", "type": "产品", "status": "可转化", "note": "已用于批量生产"},
            {"name": "焊接接头金相分析报告", "type": "服务", "status": "可转化", "note": "CMA 资质"},
        ],
        {
            "cycle_days_max": 60,
            "person_months": 8,
            "onsite": True,
            "fee_mode": "按次检测 + 工艺开发",
            "budget_min": 3,
            "budget_max": 25,
            "delivery_forms": ["试验报告", "工艺参数包"],
        },
        "金相显微镜、万能试验机、焊接试验台",
        contact,
    )
    _card(
        db,
        teams[5],
        "工业余热回收与能耗诊断",
        ["NY-JN", "NY-ZZ"],
        "空压站、换热站与产线余热回收，提供能耗诊断、方案设计与节能量测算。",
        [
            {"name": "余热回收率", "value": 65, "unit": "%", "direction": "higher"},
            {"name": "节电率", "value": 8, "unit": "%", "direction": "higher"},
        ],
        [
            {"name": "空压站余热回收方案", "type": "产品", "status": "可转化", "note": "已落地 6 个项目"},
            {"name": "能耗监测原型系统", "type": "软件", "status": "可转化", "note": "支持 200 点位"},
        ],
        {
            "cycle_days_max": 90,
            "person_months": 12,
            "onsite": True,
            "fee_mode": "节能分享 + 项目费",
            "budget_min": 5,
            "budget_max": 30,
            "delivery_forms": ["诊断报告", "工程实施"],
        },
        "烟气分析仪、流量计、能耗采集终端",
        contact,
    )
    _card(
        db,
        teams[6],
        "产线电气改造与设备数据采集",
        ["DQ-ZZ", "JX-ZZ"],
        "老旧机床不改本体加装采集模块，支持 Modbus/OPC UA/Profinet 协议转换与 OEE 数据上报。",
        [
            {"name": "单台改造成本", "value": 0.8, "unit": "万元", "direction": "lower"},
            {"name": "数据采集延迟", "value": 5, "unit": "秒", "direction": "lower"},
            {"name": "支持协议数", "value": 12, "unit": "种", "direction": "higher"},
        ],
        [
            {"name": "老机床数据采集网关", "type": "样机", "status": "可转化", "note": "已在 32 台机床验证"},
            {"name": "OEE 看板系统", "type": "软件", "status": "可转化", "note": "支持多厂区"},
        ],
        {
            "cycle_days_max": 45,
            "person_months": 9,
            "onsite": True,
            "fee_mode": "按点位 + 实施费",
            "budget_min": 5,
            "budget_max": 25,
            "delivery_forms": ["硬件 + 软件", "现场实施"],
        },
        "PLC 实验台、协议分析仪、边缘网关",
        contact,
    )
    _card(
        db,
        teams[7],
        "工业数据平台与 OEE 看板",
        ["JSJ-XX", "JSJ-ZZ"],
        "多源设备数据接入、清洗与可视化，提供 OEE、能耗、质量看板与移动端小程序。",
        [
            {"name": "接入设备数", "value": 500, "unit": "台", "direction": "higher"},
            {"name": "看板刷新延迟", "value": 10, "unit": "秒", "direction": "lower"},
        ],
        [
            {"name": "中小企业能耗监测平台", "type": "软件", "status": "可转化", "note": "已上线 4 家企业"},
            {"name": "设备 OEE 小程序", "type": "软件", "status": "可转化", "note": "微信小程序"},
        ],
        {
            "cycle_days_max": 60,
            "person_months": 12,
            "onsite": False,
            "fee_mode": "SaaS 订阅 + 定制开发",
            "budget_min": 3,
            "budget_max": 30,
            "delivery_forms": ["SaaS", "私有化部署"],
        },
        "数据服务器、边缘网关、测试机床",
        contact,
    )

    # ---------- 成果 ----------
    achievement_specs = [
        (
            teams[0],
            "零件尺寸在线检测系统（已在 3 条产线运行）",
            "自研标定与亚像素边缘算法，重复精度 ±0.02mm。",
            "软件",
            ["JX-ZZ", "JSJ-ZZ"],
            "IND-ZZ",
            "可转化",
        ),
        (
            teams[1],
            "装配式构件 BIM 参数化出图工具",
            "覆盖 12 类构件，单构件出图时间从 2 小时降到 15 分钟。",
            "软件",
            ["JZ-ZZ", "JSJ-XX"],
            "IND-ZZ",
            "可转化",
        ),
        (
            teams[2],
            "工业设备振动监测与早期故障预警",
            "基于边缘计算的振动特征提取，提前 7 天预警轴承故障。",
            "样机",
            ["JSJ-ZZ", "JX-ZZ"],
            "IND-ZZ",
            "可转化",
        ),
        (
            teams[4],
            "混凝土强度快速无损检测与评估",
            "回弹-超声综合法，现场 10 分钟给出强度推定值。",
            "产品",
            ["JZ-ZZ", "CL-JZ"],
            "IND-XC",
            "可转化",
        ),
        (
            teams[5],
            "面向中小企业的能耗监测原型系统",
            "支持 200 个采集点位，按设备分项统计并给出峰谷调度建议。",
            "软件",
            ["NY-JN", "JSJ-XX"],
            "IND-JN",
            "可转化",
        ),
        (
            teams[7],
            "产线 OEE 数据看板与移动端小程序",
            "多源设备数据接入，OEE 计算与停机原因分析。",
            "软件",
            ["JSJ-XX", "JSJ-ZZ"],
            "IND-XX",
            "可转化",
        ),
    ]
    for team, title, summary, type_, codes, industry, tech_status in achievement_specs:
        db.add(
            Achievement(
                team_id=team.id,
                title=title,
                summary=summary,
                content_json=_doc(
                    title,
                    summary,
                    f"{team.college} · {team.name}",
                    "智能制造",
                    "",
                    "",
                    [("成果简介", summary), ("适用场景", "面向浑南区制造企业的产线检测、数据采集与工艺优化场景。")],
                    [("3 条", "已运行产线"), ("±0.02mm", "重复精度")],
                    contact,
                ),
                type=type_,
                discipline_codes=codes,
                industry_code=industry,
                tech_status=tech_status,
                ip_owner=f"{team.school}",
                keywords=f"{title} {summary}",
                audit_status=AuditStatus.APPROVED.value,
                view_count=320,
                favorite_count=48,
                like_count=36,
            )
        )

    # ---------- 需求 ----------
    demand_specs = [
        {
            "enterprise": enterprises[0],
            "title": "铸件表面缺陷视觉检测，产线节拍 45 秒",
            "summary": "两条打磨线仍靠人眼，漏检率 8%，希望不停线完成在线检测。",
            "codes": ["JX-ZZ", "JSJ-ZZ"],
            "industry": "IND-ZZ",
            "problem": "打磨线终检工位靠人眼目检，砂眼、气孔、裂纹在反光条件下难辨认，夜班漏检明显。",
            "loss": "两条线共 6 名终检员，漏检率 8%，一年因此损失 120 万元，返工工时约 900 小时。",
            "goals": [
                {"name": "最小可检缺陷尺寸", "value": 0.2, "unit": "mm", "direction": "lower"},
                {"name": "漏检率", "value": 2.0, "unit": "%", "direction": "lower"},
                {"name": "单件检测节拍", "value": 45, "unit": "秒", "direction": "lower"},
            ],
            "constraints": {
                "budget_min": 15,
                "budget_max": 25,
                "budget_text": "15–25 万",
                "cycle_days": 56,
                "cycle_text": "8 周内进场",
                "delivery_form": "软硬件一体，现场实施",
            },
            "cooperation": ["场地", "数据", "样件", "人员", "试验条件"],
            "contacts": [{"label": "电话", "value": "139-0000-0001"}, {"label": "邮箱", "value": "chen@example.com"}],
            "sections": [
                ("两条打磨线仍靠人眼，漏检率 8%", "终检工位在打磨线末端，工件表面反光强，砂眼与裂纹在荧光灯下几乎不可见。夜班 3 人轮岗，连续作业 2 小时后漏检率明显上升。"),
                ("成像、算力、通信三块先说清楚", "现场可提供 800mm 宽安装横梁与 220V 电源；相机不得影响现有 45 秒节拍；检测结果通过 PLC IO 与产线剔除机构联动。"),
                ("验收标准", "在连续 8 小时试运行中，漏检率不高于 2%，误检率不高于 5%，单件检测时间不超过 45 秒。"),
            ],
            "stats": [("8%", "当前漏检率"), ("45 秒", "产线节拍"), ("120 万", "年损失")],
            "favorite": 128,
            "like": 96,
        },
        {
            "enterprise": enterprises[1],
            "title": "32 台老机床的数据采集与 OEE 看板",
            "summary": "设备品牌杂、年代跨度大，需要一套不改机床本体的采集方案。",
            "codes": ["JSJ-ZZ", "JX-ZZ"],
            "industry": "IND-ZZ",
            "problem": "32 台机床分布在 3 个车间，品牌与年代不一，多数只有本地数显，无法统计停机与节拍。",
            "loss": "每月人工抄表 60 工时，停机原因无法追溯，一年因此损失约 80 万元。",
            "goals": [
                {"name": "接入机床数量", "value": 32, "unit": "台", "direction": "higher"},
                {"name": "数据刷新周期", "value": 5, "unit": "秒", "direction": "lower"},
            ],
            "constraints": {
                "budget_min": 8,
                "budget_max": 12,
                "budget_text": "8–12 万",
                "cycle_days": 45,
                "cycle_text": "6 周内上线",
                "delivery_form": "采集硬件 + 看板软件",
            },
            "cooperation": ["场地", "数据", "人员"],
            "contacts": [{"label": "电话", "value": "139-0000-0002"}],
            "sections": [
                ("设备品牌杂、年代跨度大", "最早一台机床为 2003 年购入，只有 RS232 输出；最新一台支持 OPC UA。"),
                ("不改机床本体的采集方案", "通过电流互感器、振动传感器与协议网关三种方式混合采集，避免停机改造。"),
                ("验收标准", "32 台设备数据全部接入，OEE 看板可查看班次、停机原因与节拍趋势。"),
            ],
            "stats": [("32 台", "待接入设备"), ("60 工时", "每月人工抄表"), ("80 万", "年损失")],
            "favorite": 96,
            "like": 74,
        },
        {
            "enterprise": enterprises[2],
            "title": "板式换热器焊接工艺参数寻优",
            "summary": "薄板焊接变形与气孔率偏高，希望做一轮工艺窗口试验。",
            "codes": ["CL-XC", "JX-ZZ"],
            "industry": "IND-XC",
            "problem": "0.8mm 不锈钢薄板焊接后变形超差，气孔率约 3%，返修比例高。",
            "loss": "每月返修 120 件，单件返修 2 小时，一年损失约 200 万元。",
            "goals": [
                {"name": "焊接变形量", "value": 0.5, "unit": "mm", "direction": "lower"},
                {"name": "气孔率", "value": 1.0, "unit": "%", "direction": "lower"},
            ],
            "constraints": {
                "budget_min": 15,
                "budget_max": 20,
                "budget_text": "20 万",
                "cycle_days": 60,
                "cycle_text": "2 个月内完成",
                "delivery_form": "工艺参数包 + 试验报告",
            },
            "cooperation": ["场地", "样件", "试验条件"],
            "contacts": [{"label": "电话", "value": "139-0000-0003"}],
            "sections": [
                ("薄板焊接变形与气孔率偏高", "换热器板片厚度 0.8mm，现有焊接电流与保护气流量靠老师傅经验，批次稳定性差。"),
                ("希望做一轮工艺窗口试验", "覆盖电流、焊接速度、保护气流量三因素，给出可复现的参数窗口。"),
                ("验收标准", "变形量控制在 0.5mm 以内，气孔率低于 1%，并提供 3 组可复现工艺参数。"),
            ],
            "stats": [("3%", "当前气孔率"), ("120 件", "月返修量"), ("200 万", "年损失")],
            "favorite": 74,
            "like": 65,
        },
        {
            "enterprise": enterprises[3],
            "title": "立体库 12 台 AGV 的多车调度算法",
            "summary": "现有调度靠人工设优先级，拥堵时段平均等待 6 分钟。",
            "codes": ["JSJ-ZZ", "DQ-ZZ"],
            "industry": "IND-XX",
            "problem": "12 台 AGV 共用 4 条主通道，任务高峰时人工设置优先级，拥堵与死锁频发。",
            "loss": "高峰期平均等待 6 分钟，每天损失约 40 个出库工时，一年约 60 万元。",
            "goals": [
                {"name": "平均等待时间", "value": 2, "unit": "分钟", "direction": "lower"},
                {"name": "调度 AGV 数量", "value": 12, "unit": "台", "direction": "higher"},
            ],
            "constraints": {
                "budget_min": 25,
                "budget_max": 40,
                "budget_text": "25–40 万",
                "cycle_days": 90,
                "cycle_text": "3 个月内上线",
                "delivery_form": "算法软件 + 现场调试",
            },
            "cooperation": ["场地", "数据", "人员", "试验条件"],
            "contacts": [{"label": "电话", "value": "139-0000-0004"}],
            "sections": [
                ("人工设优先级，拥堵时段平均等待 6 分钟", "WMS 只下发任务，不管路径冲突；司机在平板上手动置顶，导致主通道频繁堵死。"),
                ("多车调度与仿真先行", "希望先在仿真环境验证 12 台车调度策略，再接入现场 WMS。"),
                ("验收标准", "平均等待时间不超过 2 分钟，连续 72 小时无死锁，任务完成率不低于 99%。"),
            ],
            "stats": [("12 台", "AGV 规模"), ("6 分钟", "平均等待"), ("60 万", "年损失")],
            "favorite": 153,
            "like": 88,
        },
        {
            "enterprise": enterprises[4],
            "title": "产线能耗采集与节电优化方案",
            "summary": "现有电表只统计总用量，希望按设备分项采集并给出峰谷调度建议。",
            "codes": ["NY-JN", "DQ-ZZ"],
            "industry": "IND-JN",
            "problem": "车间只有一块总表，无法定位高耗能设备，峰谷用电没有调度依据。",
            "loss": "每月电费 18 万元，峰段占比 45%，一年可优化空间约 30 万元。",
            "goals": [
                {"name": "分项采集回路", "value": 24, "unit": "路", "direction": "higher"},
                {"name": "综合节电率", "value": 8, "unit": "%", "direction": "higher"},
            ],
            "constraints": {
                "budget_min": 10,
                "budget_max": 18,
                "budget_text": "10–18 万",
                "cycle_days": 45,
                "cycle_text": "6 周内完成",
                "delivery_form": "采集终端 + 能耗看板",
            },
            "cooperation": ["场地", "数据", "人员"],
            "contacts": [{"label": "电话", "value": "139-0000-0005"}],
            "sections": [
                ("只有总表，无法定位高耗能设备", "冲压、焊装、涂装三条线共用一个总表，班次之间无法对比。"),
                ("按设备分项采集", "在 24 个回路加装互感器与采集终端，数据上传到能耗平台。"),
                ("验收标准", "24 路数据完整接入，月度节电率不低于 8%，并给出峰谷调度建议。"),
            ],
            "stats": [("18 万", "月电费"), ("45%", "峰段占比"), ("30 万", "年优化空间")],
            "favorite": 88,
            "like": 70,
        },
    ]

    demands: list[Demand] = []
    for spec in demand_specs:
        enterprise: Enterprise = spec["enterprise"]
        contacts = spec["contacts"]
        demand = Demand(
            enterprise_id=enterprise.id,
            user_id=enterprise.user_id,
            title=spec["title"],
            summary=spec["summary"],
            content_json=_doc(
                spec["title"],
                spec["summary"],
                enterprise.name,
                "智能制造",
                spec["constraints"]["budget_text"],
                spec["constraints"]["cycle_text"],
                spec["sections"],
                spec["stats"],
                contacts,
            ),
            discipline_codes=spec["codes"],
            industry_code=spec["industry"],
            problem_desc=spec["problem"],
            current_loss=spec["loss"],
            loss_amount=None,
            loss_hours=None,
            expected_goals=spec["goals"],
            constraints=spec["constraints"],
            cooperation=spec["cooperation"],
            contact=contacts,
            publish_mode="public",
            status=DemandStatus.PENDING_DISPATCH.value,
            audit_status=AuditStatus.APPROVED.value,
            published_at=utcnow() - timedelta(days=3),
            favorite_count=spec["favorite"],
            like_count=spec["like"],
            view_count=spec["favorite"] * 8,
        )
        # 依据文案回填损失金额/工时
        from app.services.audit_rules import extract_loss_metrics

        demand.loss_amount, demand.loss_hours = extract_loss_metrics(spec["loss"])
        db.add(demand)
        db.flush()
        demands.append(demand)

    db.commit()

    # 前四条按三维规则派送
    for demand in demands[:4]:
        dispatch_engine.publish_demand(db, demand)
    db.commit()

    # 演示一条已认领、洽谈中的对接
    target_demand = demands[0]
    target_team = teams[0]
    dispatch = (
        db.query(Dispatch)
        .filter(Dispatch.demand_id == target_demand.id, Dispatch.team_id == target_team.id)
        .first()
    )
    if dispatch:
        dispatch.status = DispatchStatus.ACCEPTED.value
        dispatch.responded_at = utcnow()
        db.query(Dispatch).filter(
            Dispatch.demand_id == target_demand.id,
            Dispatch.id != dispatch.id,
            Dispatch.status == DispatchStatus.PENDING.value,
        ).update({Dispatch.status: DispatchStatus.CLOSED.value, Dispatch.reason: "需求已被其他团队认领"})
        target_demand.status = DemandStatus.NEGOTIATING.value
        target_demand.in_ai_pool = False
        docking = Docking(
            demand_id=target_demand.id,
            team_id=target_team.id,
            enterprise_id=target_demand.enterprise_id,
            dispatch_id=dispatch.id,
            status=DockingStatus.NEGOTIATING.value,
            contact_exchanged=True,
            last_action="已完成需求澄清会，准备现场勘查",
        )
        db.add(docking)
        db.flush()
        db.add(
            DockingLog(
                docking_id=docking.id,
                from_status="",
                to_status=DockingStatus.CLAIMED.value,
                action="认领",
                note="团队提交方案要点",
                operator_id=target_team.user_id,
                created_at=utcnow() - timedelta(days=2),
            )
        )
        db.add(
            DockingLog(
                docking_id=docking.id,
                from_status=DockingStatus.CLAIMED.value,
                to_status=DockingStatus.NEGOTIATING.value,
                action="状态流转",
                note="双方约定周四现场勘查",
                operator_id=target_demand.user_id,
                created_at=utcnow() - timedelta(days=1),
            )
        )
        db.add(
            DockingMessage(
                docking_id=docking.id,
                sender_id=target_demand.user_id,
                content="现场横梁高度 4.2 米，打磨线振动较大，请带防尘罩和阻尼支架。",
                created_at=utcnow() - timedelta(days=1),
            )
        )
        db.commit()


def seed_all(db: Session) -> None:
    seed_codes(db)
    _admin(db)
    if settings.SEED_ON_STARTUP:
        seed_demo(db)
    _backfill_enterprise_codes(db)


def _backfill_enterprise_codes(db: Session) -> None:
    """老库没有企业学科编码时，按产业给一个可用的默认交叉编码。"""
    defaults = {
        "IND-ZZ": ["JX-ZZ"],
        "IND-JN": ["JX-JN", "NY-JN"],
        "IND-XX": ["JSJ-XX"],
        "IND-XC": ["JZ-XC"],
    }
    changed = False
    for item in db.query(Enterprise).filter(Enterprise.discipline_codes == []).all():
        codes = defaults.get(item.industry_code)
        if codes:
            item.discipline_codes = codes
            changed = True
    if changed:
        db.commit()
