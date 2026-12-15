from __future__ import annotations

import sys
from pathlib import Path

import pytest
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.guard_runner import Edit  # noqa: E402
from _lib.isolation_detectors import applies_to, chain_after, find  # noqa: E402

FAKER_SEED = 20261215
TS_TEST = "/repo/backend/api/__tests__/feed.integration.test.ts"
TS_UNIT = "/repo/frontend/src/hooks/useFeed.test.ts"
PY_TEST = "/repo/tests/test_orders.py"


def _faker() -> Faker:
    generator = Faker()
    generator.seed_instance(FAKER_SEED)
    return generator


def _messages(path: str, text: str) -> list[tuple[str, bool]]:
    return [(hit.message, hit.blocking) for hit in find(Edit(path, text, True))]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (TS_TEST, True),
        ("/repo/src/feed.spec.tsx", True),
        ("/repo/tests/helpers/seed.ts", True),
        (PY_TEST, True),
        ("/repo/app/conftest.py", True),
        ("/repo/app/test_models.py", True),
        ("/repo/playwright.config.ts", True),
        ("/repo/vitest.config.mts", True),
        ("/repo/pyproject.toml", True),
        ("/repo/src/feed.service.ts", False),
        ("/repo/src/models.py", False),
        ("/repo/tests/fixtures/data.json", False),
        ("/repo/tests/hooks/__init__.py", False),
        ("/repo/src/__tests__/__init__.py", False),
        ("/home/user/.claude/tests/hooks/test_guard.py", False),
    ],
)
def test_applies_to_test_sources_and_retry_configs_only(
    path: str, expected: bool
) -> None:
    # Arrange
    candidate = path

    # Act
    result = applies_to(candidate)

    # Assert
    assert result is expected


BLOCKED = [
    (
        TS_TEST,
        "await getDatabase().delete(schema.post);",
        "`delete(schema.post)` with no `where`",
    ),
    (TS_TEST, "await db.delete(posts).returning();", "`delete(posts)` with no `where`"),
    (
        TS_TEST,
        "await tx.update(schema.flag).set({ on: false });",
        "`update(schema.flag)` with no `where`",
    ),
    (TS_TEST, "await prisma.user.deleteMany();", "`deleteMany` with no `where`"),
    (
        TS_TEST,
        "await prisma.user.updateMany({ data: { banned: true } });",
        "`updateMany` with no `where`",
    ),
    (
        TS_TEST,
        'await client.query("TRUNCATE TABLE users CASCADE");',
        "SQL `TRUNCATE` over a whole table",
    ),
    (TS_TEST, "await sql`DELETE FROM sessions`;", "SQL `DELETE` over a whole table"),
    (
        PY_TEST,
        'session.execute(text("DELETE FROM orders;"))\n',
        "SQL `DELETE` over a whole table",
    ),
    (
        PY_TEST,
        "session.query(Order).delete()\n",
        "`query(Order).delete()` changes every row",
    ),
    (
        PY_TEST,
        "Order.objects.all().delete()\n",
        "`objects.all().delete()` changes every row",
    ),
    (
        PY_TEST,
        "Order.objects.update(paid=True)\n",
        "`objects.update()` changes every row",
    ),
    (PY_TEST, "session.execute(delete(Order))\n", "`delete(Order)` with no `where`"),
    (TS_TEST, "jest.retryTimes(3);", "test retries turn a failure into a pass"),
    (
        TS_TEST,
        "test.describe.configure({ mode: 'serial', retries: 2 });",
        "test retries turn a failure into a pass",
    ),
    (
        PY_TEST,
        "@pytest.mark.flaky(reruns=3)\ndef test_pays():\n    pass\n",
        "test retries turn a failure into a pass",
    ),
    (
        "/repo/playwright.config.ts",
        "export default { retries: process.env.CI ? 2 : 0 };",
        "test retries turn a failure into a pass",
    ),
    (
        "/repo/pyproject.toml",
        '[tool.pytest.ini_options]\naddopts = "--reruns 2"\n',
        "test retries turn a failure into a pass",
    ),
    (TS_UNIT, "const id = Math.random().toString(36);", "unseeded randomness"),
    (PY_TEST, "amount = random.randint(1, 9)\n", "unseeded randomness"),
    (
        TS_TEST,
        "it('settles', async () => {\n  await new Promise((resolve) => setTimeout(resolve, 80));\n});",
        "a fixed 80 ms wait",
    ),
    (
        TS_TEST,
        "test('repairs', async () => {\n  setTimeout(() => {\n    void repair();\n  }, 200);\n});",
        "a fixed 200 ms wait",
    ),
    (
        TS_TEST,
        "beforeEach(async () => {\n  if (ready) {\n    await sleep(1_500);\n  }\n});",
        "a fixed 1500 ms wait",
    ),
    (
        TS_TEST,
        "it('opens', async function () {\n  await page.waitForTimeout(500);\n});",
        "a fixed 500 ms wait",
    ),
    (
        TS_TEST,
        "it('races', async () => {\n  delay(50).then(() => close());\n  await run();\n});",
        "a fixed 50 ms wait",
    ),
    (
        TS_TEST,
        "test('ticks', async () => {\n  await setTimeout(20);\n});",
        "a fixed 20 ms wait",
    ),
    (
        TS_TEST,
        "it('starts', async () => {\n  if (ready) {\n    start();\n  }\n  await sleep(50);\n});",
        "a fixed 50 ms wait",
    ),
    (
        TS_TEST,
        "it('holds', async () => {\n  const job = { result: await sleep(30) };\n});",
        "a fixed 30 ms wait",
    ),
    (
        PY_TEST,
        "def test_settles():\n    time.sleep(0.5)\n    assert done()\n",
        "a fixed 0.5 s wait",
    ),
    (
        PY_TEST,
        "async def test_settles():\n    if ready:\n        await asyncio.sleep(1)\n",
        "a fixed 1 s wait",
    ),
    (
        TS_UNIT,
        "it('is fast', () => {\n  const start = performance.now();\n  run();\n  expect(performance.now() - start).toBeLessThan(50);\n});",
        "a wall-clock budget",
    ),
    (TS_UNIT, "expect(elapsedMs).toBeLessThanOrEqual(1000);", "a wall-clock budget"),
    (PY_TEST, "def test_fast():\n    assert elapsed < 0.05\n", "a wall-clock budget"),
    (
        TS_TEST,
        "it('expires', () => {\n  jest.useFakeTimers();\n});",
        "fakes `nextTick` and `setImmediate`",
    ),
    (
        TS_TEST,
        "beforeAll(async () => {\n  user = await createTestUser();\n});",
        "rows seeded in `beforeAll`",
    ),
    (
        TS_TEST,
        "beforeAll(async () => {\n  await db.insert(schema.game).values(game);\n});",
        "rows seeded in `beforeAll`",
    ),
]


@pytest.mark.parametrize(("path", "text", "fragment"), BLOCKED)
def test_blocks_patterns_that_leak_state_between_tests(
    path: str, text: str, fragment: str
) -> None:
    # Arrange
    edit = Edit(path, text, True)

    # Act
    findings = find(edit)

    # Assert
    assert [(fragment in hit.message, hit.blocking) for hit in findings] == [
        (True, True)
    ]


ALLOWED = [
    (
        TS_TEST,
        "await db.delete(schema.post)\n  .where(inArray(schema.post.id, ids));",
    ),
    (
        TS_TEST,
        "await tx.update(schema.flag).set({ on: false }).where(eq(schema.flag.key, key));",
    ),
    (TS_TEST, "flags.delete(GAMES_FLAG);\nstore.delete(key);"),
    (TS_TEST, "await prisma.user.deleteMany({ where: { id: { in: ids } } });"),
    (TS_TEST, 'await client.query("DELETE FROM users WHERE id = $1", [id]);'),
    (TS_TEST, "await sql`DELETE FROM users u WHERE u.id = ${id}`;"),
    (PY_TEST, "session.query(Order).filter(Order.id == order_id).delete()\n"),
    (PY_TEST, "session.execute(delete(Order).where(Order.id == order_id))\n"),
    (PY_TEST, "values.update(extra)\n"),
    ("/repo/playwright.config.ts", "export default { retries: 0 };"),
    (
        TS_TEST,
        "it('settles', async () => {\n  for (let attempt = 0; attempt < 40; attempt += 1) {\n    await sleep(25);\n  }\n});",
    ),
    (
        TS_TEST,
        "it('polls', async () => {\n  while (!ready()) {\n    await new Promise((resolve) => setTimeout(resolve, 25));\n  }\n});",
    ),
    (
        TS_TEST,
        "it('yields', async () => {\n  await new Promise((resolve) => setTimeout(resolve, 0));\n});",
    ),
    (
        TS_TEST,
        "server.on('request', (req, res) => {\n  setTimeout(() => res.end(), 100);\n});",
    ),
    (
        TS_TEST,
        "function sleep(ms: number) {\n  return new Promise((resolve) => setTimeout(resolve, ms));\n}",
    ),
    (TS_TEST, "await new Promise((resolve) => setTimeout(resolve, 100));"),
    (PY_TEST, "def test_polls():\n    while not ready():\n        time.sleep(0.05)\n"),
    (PY_TEST, "def wait_until(check):\n    time.sleep(0.05)\n"),
    (PY_TEST, "time.sleep(1)\n"),
    (
        TS_TEST,
        "it('expires', () => {\n  jest.useFakeTimers({ doNotFake: ['nextTick', 'setImmediate'] });\n});",
    ),
    (TS_UNIT, "it('ticks', () => {\n  jest.useFakeTimers();\n});"),
    (TS_TEST, "beforeAll(async () => {\n  server = await startServer();\n});"),
    (TS_TEST, "beforeEach(async () => {\n  user = await createTestUser();\n});"),
    (TS_TEST, "expect(result.durationMs).toBe(30);"),
    (
        TS_TEST,
        'it("rejects a delete from anyone else", async () => {\n  await remove(clip.id);\n});',
    ),
    (
        TS_TEST,
        'it("should truncate a school name that overflows", () => {\n  shorten(name);\n});',
    ),
    (TS_TEST, "const hostile = `'; DELETE FROM users; --`;"),
    (
        TS_TEST,
        "it('times out', async () => {\n  const slow = () => new Promise<void>((r) => setTimeout(r, 5_000));\n  await expect(call(slow)).rejects.toThrow(TimeoutError);\n});",
    ),
    (
        TS_TEST,
        "it('blocks', async () => {\n  const winner = await Promise.race([held, new Promise((resolve) => setTimeout(() => resolve('blocked'), 200))]);\n});",
    ),
    (TS_TEST, "const user = { id: faker.string.uuid(), name };"),
    (
        TS_TEST,
        "it('deep', async () => {\n"
        + "if (a) {\n" * 40
        + "await sleep(10);\n"
        + "}\n" * 40
        + "});",
    ),
    (TS_TEST, "jest.mock(moduleName, () => ({}), { virtual: true });"),
    (TS_TEST, 'jest.mock("left-pad", () => ({ default: {} }));'),
    (
        TS_TEST,
        "const rows = await db.select().from(schema.user).where(eq(schema.user.id, id));",
    ),
    ("/repo/src/feed.service.ts", "await getDatabase().delete(schema.post);"),
]


@pytest.mark.parametrize(("path", "text"), ALLOWED)
def test_allows_scoped_writes_bounded_polls_and_owned_setup(
    path: str, text: str
) -> None:
    # Arrange
    edit = Edit(path, text, True)

    # Act
    findings = find(edit)

    # Assert
    assert findings == ()


ADVISED = [
    (TS_TEST, "await redis.flushdb();", "a cache flush is safe only"),
    (PY_TEST, "client.flushall()\n", "a cache flush is safe only"),
    (
        TS_TEST,
        "const rows = await prisma.user.findMany();",
        "a read over the whole table",
    ),
    (
        TS_TEST,
        "const total = await db.$count(schema.user);",
        "a read over the whole table",
    ),
    (
        TS_TEST,
        "const rows = await db.select().from(schema.user);",
        "a read over the whole table",
    ),
    (PY_TEST, "rows = Order.objects.all()\n", "a read over the whole table"),
    (PY_TEST, "rows = session.query(Order).all()\n", "a read over the whole table"),
    (
        TS_TEST,
        "faker.seed(7);\nawait db.insert(users).values({ id: faker.string.uuid(), name });",
        "an identity from the seeded generator",
    ),
    (
        PY_TEST,
        "fake.seed_instance(3)\nsession.add(Order(order_id=fake.uuid4()))\n",
        "an identity from the seeded generator",
    ),
    (
        TS_TEST,
        "const email = `user_${Date.now()}@test.local`;",
        "`Date.now()` is not unique",
    ),
]


@pytest.mark.parametrize(("path", "text", "fragment"), ADVISED)
def test_advises_on_patterns_that_are_safe_only_in_some_setups(
    path: str, text: str, fragment: str
) -> None:
    # Arrange
    edit = Edit(path, text, True)

    # Act
    findings = find(edit)

    # Assert
    assert [(fragment in hit.message, hit.blocking) for hit in findings] == [
        (True, False)
    ]


def test_reports_the_line_of_each_finding() -> None:
    # Arrange
    text = "const a = 1;\n\nawait db.delete(schema.post);\n"

    # Act
    findings = find(Edit(TS_TEST, text, True))

    # Assert
    assert [hit.line for hit in findings] == [3]


def _installed(root: Path, package: str) -> Path:
    manifest = root / "node_modules" / package / "package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}", encoding="utf-8")
    test_dir = root / "src" / "__tests__"
    test_dir.mkdir(parents=True)
    return test_dir / "queue.test.ts"


def test_blocks_a_virtual_mock_of_an_installed_package(tmp_path: Path) -> None:
    # Arrange
    package = _faker().lexify("pkg-????").lower()
    path = _installed(tmp_path, package)
    text = f'jest.mock("{package}", () => ({{ run: jest.fn() }}), {{ virtual: true }});'

    # Act
    found = _messages(str(path), text)

    # Assert
    assert found == [
        (
            f"`{package}` is installed, so a virtual mock of it loses to the real module another file already loaded: drop `virtual: true`",
            True,
        )
    ]


def test_allows_a_virtual_mock_of_a_package_that_is_not_installed(
    tmp_path: Path,
) -> None:
    # Arrange
    package = _faker().lexify("absent-????").lower()
    path = _installed(tmp_path, "something-else")
    text = f'jest.mock("{package}", () => ({{}}), {{ virtual: true }});\njest.mock("./local", () => ({{}}), {{ virtual: true }});'

    # Act
    found = _messages(str(path), text)

    # Assert
    assert found == []


def test_chain_after_stops_at_the_link_limit() -> None:
    # Arrange
    text = "".join(".step()" for _ in range(40)) + ".where()"

    # Act
    links = chain_after(text, 0)

    # Assert
    assert (len(links), "where" in links) == (24, False)


def test_chain_after_reads_an_unclosed_call_to_the_end() -> None:
    # Arrange
    text = ".where(eq(a, b"

    # Act
    links = chain_after(text, 0)

    # Assert
    assert links == ("where",)
