from __future__ import annotations

from fastapi.testclient import TestClient


def login(client: TestClient, phone: str, password: str = "Demo@123456") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def demand_payload(title: str, **overrides) -> dict:
    payload = {
        "title": title,
        "summary": "用于后端自动化测试的需求",
        "discipline_codes": ["JX-ZZ"],
        "industry_code": "IND-ZZ",
        "problem_desc": "产线检测节拍不稳定，人工复检比例偏高，需要优化。",
        "current_loss": "一年因此损失 80 万元，每月多耗 40 工时。",
        "expected_goals": [
            {"name": "检测精度", "value": 0.05, "unit": "mm"},
            {"name": "检测节拍", "value": 3, "unit": "秒"},
        ],
        "constraints": {
            "budget_text": "20 万",
            "budget_min": 20,
            "budget_max": 20,
            "cycle_days": 60,
            "cycle_text": "2 个月",
        },
        "cooperation": ["场地", "数据"],
        "contact": [{"label": "电话", "value": "13900000001"}],
        "publish_mode": "public",
        "submit": True,
    }
    payload.update(overrides)
    return payload


def test_health_and_code_tree(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["database"] == "ok"

    tree = client.get("/api/v1/codes/tree")
    assert tree.status_code == 200
    body = tree.json()
    assert len(body["disciplines"]) == 7
    assert len(body["crosses"]) == 28
    assert {item["code"] for item in body["industries"]} == {"IND-ZZ", "IND-XX", "IND-XC", "IND-JN"}


def test_seed_accounts_and_roles(client: TestClient) -> None:
    admin = login(client, "13800000000", "Admin@123456")
    enterprise = login(client, "13900000001")
    team = login(client, "13900000011")

    assert client.get("/api/v1/auth/me", headers=admin).json()["role"] == "admin"
    assert client.get("/api/v1/auth/me", headers=enterprise).json()["role"] == "enterprise"
    assert client.get("/api/v1/auth/me", headers=team).json()["role"] == "team"

    # 未登录只能看到公开需求
    assert client.get("/api/v1/demands").status_code == 200
    assert client.get("/api/v1/admin/stats/overview").status_code == 401


def test_demand_audit_rule_and_full_docking_flow(client: TestClient) -> None:
    enterprise = login(client, "13900000001")
    admin = login(client, "13800000000", "Admin@123456")
    team = login(client, "13900000011")

    bad = demand_payload("测试需求：损失未量化")
    bad["current_loss"] = "现在效率比较低，影响很大。"
    response = client.post("/api/v1/demands", json=bad, headers=enterprise)
    assert response.status_code == 422
    assert response.json()["code"] == "DEMAND_LOSS_NOT_QUANTIFIED"

    created = client.post(
        "/api/v1/demands", json=demand_payload("测试需求：视觉检测节拍优化"), headers=enterprise
    )
    assert created.status_code == 201, created.text
    demand_id = created.json()["id"]
    assert created.json()["status"] == "pending_review"
    assert created.json()["loss_amount"] == 80
    assert created.json()["loss_hours"] == 40

    audited = client.post(
        f"/api/v1/admin/demands/{demand_id}/audit",
        json={"approved": True, "reason": ""},
        headers=admin,
    )
    assert audited.status_code == 200, audited.text
    assert audited.json()["status"] == "dispatched"
    assert audited.json()["dispatch_round"] == 1

    inbox = client.get("/api/v1/dispatch/mine", headers=team)
    assert inbox.status_code == 200
    target = next(item for item in inbox.json()["items"] if item["demand_id"] == demand_id)

    accepted = client.post(
        f"/api/v1/dispatch/{target['id']}/accept", json={"note": "可承接，安排现场勘查"}, headers=team
    )
    assert accepted.status_code == 200, accepted.text
    docking_id = accepted.json()["docking_id"]

    detail = client.get(f"/api/v1/dockings/{docking_id}", headers=team)
    assert detail.status_code == 200
    assert detail.json()["status"] == "claimed"
    assert detail.json()["demand_status_label"] == "已认领"

    contact = client.get(f"/api/v1/demands/{demand_id}/contact", headers=team)
    assert contact.status_code == 200
    assert contact.json()["visible"] is True

    negotiating = client.post(
        f"/api/v1/dockings/{docking_id}/transition",
        json={"to_status": "negotiating", "note": "安排现场勘查"},
        headers=enterprise,
    )
    assert negotiating.status_code == 200, negotiating.text
    assert negotiating.json()["status"] == "negotiating"

    signed = client.post(
        f"/api/v1/dockings/{docking_id}/transition",
        json={"to_status": "signed", "note": "合同已签"},
        headers=enterprise,
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["status"] == "signed"
    assert signed.json()["demand_status"] == "signed"


def test_capability_audit_rule(client: TestClient) -> None:
    team = login(client, "13900000011")
    admin = login(client, "13800000000", "Admin@123456")

    base = {
        "title": "测试能力卡：高精度视觉检测",
        "discipline_codes": ["JX-ZZ"],
        "capability_desc": "面向汽车零部件产线的视觉检测能力，具备成像、算法与产线集成经验。",
        "metrics": [
            {"name": "检测精度", "value": 0.02, "unit": "mm", "note": "水平较高"},
            {"name": "检测节拍", "value": 3, "unit": "秒"},
        ],
        "existing_results": [{"name": "视觉检测样机", "type": "样机", "status": "可转化"}],
        "undertaking": {"cycle_days_max": 60, "person_months": 8, "onsite": True, "fee_mode": "按项目"},
        "equipment": "工业相机与远心镜头",
        "contact": [{"label": "电话", "value": "13900000011"}],
    }
    vague = client.post("/api/v1/capabilities", json=base, headers=team)
    assert vague.status_code == 422
    assert vague.json()["code"] == "CAPABILITY_METRICS_VAGUE"

    base["metrics"] = [
        {"name": "检测精度", "value": 0.02, "unit": "mm"},
        {"name": "检测节拍", "value": 3, "unit": "秒"},
    ]
    created = client.post("/api/v1/capabilities", json=base, headers=team)
    assert created.status_code == 201, created.text
    card_id = created.json()["id"]
    assert created.json()["audit_status"] == "pending"

    approved = client.post(
        f"/api/v1/admin/capabilities/{card_id}/audit",
        json={"approved": True, "reason": ""},
        headers=admin,
    )
    assert approved.status_code == 200
    assert approved.json()["audit_status"] == "approved"


def test_demand_visibility_and_discipline_scope(client: TestClient) -> None:
    enterprise = login(client, "13900000001")
    admin = login(client, "13800000000", "Admin@123456")
    other_team = login(client, "13900000011")
    target_team = login(client, "13900000012")

    created = client.post(
        "/api/v1/demands",
        json=demand_payload(
            "测试需求：装配式建筑构件检测",
            discipline_codes=["JZ-ZZ"],
            publish_mode="discipline",
            target_discipline_codes=["DISC-JZ"],
        ),
        headers=enterprise,
    )
    assert created.status_code == 201, created.text
    demand_id = created.json()["id"]
    client.post(
        f"/api/v1/admin/demands/{demand_id}/audit",
        json={"approved": True, "reason": ""},
        headers=admin,
    )

    assert client.get(f"/api/v1/demands/{demand_id}").status_code == 403
    assert client.get(f"/api/v1/demands/{demand_id}", headers=other_team).status_code == 403
    assert client.get(f"/api/v1/demands/{demand_id}", headers=target_team).status_code == 200

    focus = f"demand:{demand_id}"
    for headers in ({}, other_team, target_team):
        graph = client.get("/api/v1/projects/network", params={"focus": focus}, headers=headers)
        assert graph.status_code == 200, graph.text
        present = focus in {node["id"] for node in graph.json()["nodes"]}
        assert present == (headers is target_team)
        if not present:
            assert all(
                focus not in (edge["source"], edge["target"], (edge["evidence"] or {}).get("demand_id"))
                for edge in graph.json()["edges"]
            )


def test_draft_can_be_saved_without_loss_metrics(client: TestClient) -> None:
    enterprise = login(client, "13900000001")
    response = client.post(
        "/api/v1/demands",
        json=demand_payload("测试需求：暂存草稿", current_loss="还没有测算", submit=False),
        headers=enterprise,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "draft"
    assert response.json()["loss_amount"] is None


def test_projects_and_search(client: TestClient) -> None:
    projects = client.get("/api/v1/projects", params={"type": "all", "page_size": 5})
    assert projects.status_code == 200
    assert projects.json()["total"] >= 5
    assert {item["type"] for item in projects.json()["items"]} <= {"demand", "achievement"}

    search = client.get("/api/v1/search", params={"q": "检测", "type": "all"})
    assert search.status_code == 200
    assert search.json()["total"] >= 1

    filtered = client.get("/api/v1/capabilities", params={"discipline": "DISC-JSJ"})
    assert filtered.status_code == 200
    assert filtered.json()["total"] >= 1


def test_project_network_has_separate_relationships_and_explains_scores(client: TestClient) -> None:
    response = client.get("/api/v1/projects/network")
    assert response.status_code == 200, response.text
    graph = response.json()
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert {node["kind"] for node in nodes.values()} == {"enterprise", "demand", "achievement"}
    assert len(graph["edges"]) == len({edge["id"] for edge in graph["edges"]})
    assert {edge["kind"] for edge in graph["edges"]} == {"ownership", "enterprise_match", "project_similarity"}
    for edge in graph["edges"]:
        assert edge["source"] in nodes and edge["target"] in nodes
        if edge["kind"] == "ownership":
            assert edge["score"] is None
            assert nodes[edge["source"]]["kind"] == "enterprise"
            assert nodes[edge["target"]]["kind"] == "demand"
        else:
            evidence = edge["evidence"]
            assert edge["score"] == sum(evidence[key] for key in graph["weights"])
            assert graph["minimum_score"] <= edge["score"] <= 100
            assert edge["source"] != edge["target"]

    energy_match = next(
        edge for edge in graph["edges"] if edge["kind"] == "enterprise_match"
        and "北方重工" in nodes[edge["source"]]["title"]
        and "能耗监测" in nodes[edge["target"]]["title"]
    )
    assert energy_match["score"] >= 55
    assert energy_match["evidence"]["demand_id"] in nodes


def test_enterprise_team_matching_is_scoped_and_does_not_dispatch(client: TestClient) -> None:
    owner = login(client, "13900000001")
    other = login(client, "13900000002")
    team = login(client, "13900000011")
    demand = next(
        item for item in client.get("/api/v1/demands/mine", headers=owner).json()["items"]
        if "铸件表面缺陷" in item["title"]
    )
    path = f"/api/v1/demands/{demand['id']}"
    before = client.get(path + "/dispatches", headers=owner).json()

    assert client.get(path + "/team-matches").status_code == 401
    assert client.get(path + "/team-matches", headers=team).status_code == 403
    assert client.get(path + "/team-matches", headers=other).status_code == 404
    preview = client.get(path + "/team-matches", headers=owner)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["demand_id"] == demand["id"]
    candidates = data["candidates"]
    assert candidates
    assert candidates == sorted(candidates, key=lambda row: (-row["score"], row["team_id"]))
    assert len({row["team_id"] for row in candidates}) == len(candidates)
    candidate = next(row for row in candidates if "精测" in row["team_name"])
    technical = candidate["score_detail"]["indicator_detail"]["technical"]
    assert any(item["score"] == 1 and item["metric"]["unit"] for item in technical["comparisons"])
    assert all(row["score"] == row["score_detail"]["total"] for row in candidates)
    assert client.get(path + "/dispatches", headers=owner).json() == before


def test_team_enterprise_matching_ranks_open_visible_demands(client: TestClient) -> None:
    team = login(client, "13900000011")
    recipient_team = login(client, "13900000012")
    publisher = login(client, "13900000002")
    admin = login(client, "13800000000", "Admin@123456")
    card = next(
        item for item in client.get("/api/v1/capabilities/mine", headers=team).json()["items"]
        if "铸件表面缺陷" in item["title"]
    )
    recipient_card = client.get("/api/v1/capabilities/mine", headers=recipient_team).json()["items"][0]
    recipient_id = recipient_card["team_id"]
    path = f"/api/v1/capabilities/{card['id']}/enterprise-matches"

    assert client.get(path).status_code == 401
    assert client.get(path, headers=publisher).status_code == 403
    assert client.get(path, headers=recipient_team).status_code == 404

    created = client.post(
        "/api/v1/demands",
        json=demand_payload(
            "测试需求：仅向指定团队开放的企业匹配",
            discipline_codes=recipient_card["discipline_codes"],
            industry_code=recipient_card["industry_codes"][0],
            publish_mode="team",
            target_team_ids=[recipient_id],
        ),
        headers=publisher,
    )
    assert created.status_code == 201, created.text
    scoped_id = created.json()["id"]
    reviewed = client.post(
        f"/api/v1/admin/demands/{scoped_id}/audit",
        json={"approved": True, "reason": ""},
        headers=admin,
    )
    assert reviewed.status_code == 200, reviewed.text

    inbox = client.get("/api/v1/dispatch/mine", headers=team).json()
    response = client.get(path, headers=team)
    assert response.status_code == 200, response.text
    results = response.json()["candidates"]
    assert results
    assert results == sorted(results, key=lambda row: (-row["score"], row["enterprise_id"]))
    assert len({candidate["enterprise_id"] for candidate in results}) == len(results)
    assert scoped_id not in {candidate["demand_id"] for candidate in results}
    for candidate in results:
        visible = client.get(f"/api/v1/demands/{candidate['demand_id']}", headers=team)
        assert visible.status_code == 200
        assert visible.json()["status"] in ("pending_dispatch", "dispatched")
        assert candidate["score"] == candidate["score_detail"]["total"]
    assert client.get("/api/v1/dispatch/mine", headers=team).json() == inbox

    recipient_path = f"/api/v1/capabilities/{recipient_card['id']}/enterprise-matches"
    visible_candidates = client.get(recipient_path, headers=recipient_team).json()["candidates"]
    assert scoped_id in {candidate["demand_id"] for candidate in visible_candidates}
