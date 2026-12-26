from app.platform.cli import build_parser


def test_cli_parser_accepts_three_management_commands():
    parser = build_parser()

    create_org = parser.parse_args(["create-org", "--slug", "demo", "--name", "演示"])
    create_staff = parser.parse_args(["create-staff", "--email", "staff@example.invalid"])
    assign_role = parser.parse_args(
        ["assign-role", "--email", "staff@example.invalid", "--org", "demo", "--role", "editor"]
    )

    assert create_org.command == "create-org"
    assert create_staff.command == "create-staff"
    assert assign_role.command == "assign-role"
