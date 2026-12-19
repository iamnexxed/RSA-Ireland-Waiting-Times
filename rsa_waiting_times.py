
import asyncio
import csv
import re
from datetime import date, datetime
from pathlib import Path
from playwright.async_api import async_playwright

URL = (
    "https://rsa.powerappsportals.com/"
    "drivertest-estimation-personal/#test-centres"
)

OUTPUT = "rsa_waiting_times.csv"
MARKDOWN_OUTPUT = "rsa_waiting_times.md"

MAX_RETRIES = 3

FIELDS = [
    "Test Centre",
    "Estimated Invitation Date",
    "Waiting Time (Weeks)",
    "Last Model Update"
]


def calculate_weeks(text):
    match = re.fullmatch(
        r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*",
        text
    )

    if not match:
        return ""

    day, month, year = map(int, match.groups())

    try:
        target = date(year, month, day)
    except ValueError:
        return ""

    return max(0, (target - date.today()).days // 7)


def valid_date(text):
    return bool(
        re.fullmatch(
            r"\s*\d{1,2}/\d{1,2}/\d{4}\s*",
            text
        )
    )


def load_results():
    if not Path(OUTPUT).exists():
        return []

    with open(
        OUTPUT,
        newline="",
        encoding="utf-8-sig"
    ) as f:
        return list(csv.DictReader(f))


def save_results(results):
    with open(
        OUTPUT,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=FIELDS
        )

        writer.writeheader()
        writer.writerows(results)


def save_markdown(results):

    successful = [
        r for r in results
        if r["Estimated Invitation Date"] != "ERROR"
    ]

    failed = [
        r for r in results
        if r["Estimated Invitation Date"] == "ERROR"
    ]

    lines = [
        "# RSA Driving Test Waiting Times",
        "",
        f"**Generated:** {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        f"**Successful:** {len(successful)} / {len(results)}",
        f"**Failed:** {len(failed)}",
        "",
        "## Waiting Time Rankings",
        "",
        "| Rank | Test Centre | Invitation Date | Waiting Time | Last Updated |",
        "|---:|---|---|---:|---|"
    ]

    for i, r in enumerate(successful, 1):

        lines.append(
            f"| {i} "
            f"| {r['Test Centre']} "
            f"| {r['Estimated Invitation Date']} "
            f"| {r['Waiting Time (Weeks)']} weeks "
            f"| {r['Last Model Update']} |"
        )

    if failed:

        lines.extend([
            "",
            "## Failed Test Centres",
            "",
            "| Test Centre | Status |",
            "|---|---|"
        ])

        for r in failed:
            lines.append(
                f"| {r['Test Centre']} | Failed |"
            )

    lines.extend([
        "",
        "---",
        "",
        "*Waiting times are estimates only and are subject to change.*",
        ""
    ])

    Path(MARKDOWN_OUTPUT).write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    print(
        f"Markdown report saved: {MARKDOWN_OUTPUT}",
        flush=True
    )


async def ensure_modal(page):

    modal = page.locator("#testCentreModal")

    if await modal.is_visible():
        return

    print("  Reopening estimator...", flush=True)

    await page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=60000
    )

    await modal.wait_for(
        state="visible",
        timeout=30000
    )


async def select_centre(page, name):

    await ensure_modal(page)

    print("  Opening dropdown...", flush=True)

    dropdown = page.locator(
        '#testCentreModal button[data-id="dtc-select"]'
    )

    await dropdown.wait_for(
        state="visible",
        timeout=15000
    )

    await dropdown.click()

    search = page.locator(
        "#testCentreModal .bs-searchbox input"
    )

    await search.fill(name)

    await page.wait_for_timeout(500)

    # Find exact visible dropdown option.
    option_data = await page.evaluate(
        """expected => {
            const items = [
                ...document.querySelectorAll(
                    '#testCentreModal .dropdown-menu.inner li'
                )
            ];

            return items
                .filter(li => {
                    const text = li.querySelector('.text');

                    return text &&
                        text.textContent.trim().toLowerCase() ===
                        expected.toLowerCase();
                })
                .length;
        }""",
        name
    )

    if option_data != 1:
        raise Exception(
            f"Expected one exact option for {name}, "
            f"found {option_data}"
        )

    # Click exact option, avoiding partial matches.
    await page.evaluate(
        """expected => {
            const items = [
                ...document.querySelectorAll(
                    '#testCentreModal .dropdown-menu.inner li'
                )
            ];

            const item = items.find(li => {
                const text = li.querySelector('.text');

                return text &&
                    text.textContent.trim().toLowerCase() ===
                    expected.toLowerCase();
            });

            if (!item) {
                throw new Error('Exact option not found');
            }

            item.querySelector('a').click();
        }""",
        name
    )

    print("  Selected:", name, flush=True)

    # Wait for the correct centre and valid invitation date.
    await page.wait_for_function(
        """expected => {
            const centre = document
                .querySelector('#lbl-tc-testcentre')
                ?.textContent.trim();

            const invitation = document
                .querySelector('#lbl-tc-expectedinvite')
                ?.textContent.trim();

            return centre &&
                centre.toLowerCase() === expected.toLowerCase() &&
                /^\\d{1,2}\\/\\d{1,2}\\/\\d{4}$/.test(
                    invitation || ''
                );
        }""",
        arg=name,
        timeout=30000
    )

    centre = (
        await page.locator(
            "#lbl-tc-testcentre"
        ).inner_text()
    ).strip()

    invitation = (
        await page.locator(
            "#lbl-tc-expectedinvite"
        ).inner_text()
    ).strip()

    updated = (
        await page.locator(
            "#lbl-tc-modelpublisheddate"
        ).inner_text()
    ).strip()

    if centre.casefold() != name.casefold():
        raise Exception(
            f"Wrong centre: expected {name}, got {centre}"
        )

    if not valid_date(invitation):
        raise Exception(
            f"Invalid invitation date: {invitation}"
        )

    return {
        "Test Centre": centre,
        "Estimated Invitation Date": invitation,
        "Waiting Time (Weeks)": calculate_weeks(invitation),
        "Last Model Update": updated
    }


async def main():

    results = [
        r for r in load_results()
        if r["Estimated Invitation Date"] != "ERROR"
    ]

    completed = {
        r["Test Centre"].strip().casefold()
        for r in results
    }

    print(
        "\nOpening RSA waiting time estimator...",
        flush=True
    )

    async with async_playwright() as p:

        browser = await p.chromium.launch(
            headless=False
        )

        page = await browser.new_page()

        page.set_default_timeout(15000)

        await page.goto(
            URL,
            wait_until="domcontentloaded",
            timeout=60000
        )

        await page.locator(
            "#testCentreModal"
        ).wait_for(
            state="visible",
            timeout=30000
        )

        await page.locator(
            "#dtc-select"
        ).wait_for(
            state="attached",
            timeout=30000
        )

        centres = await page.locator(
            "#dtc-select option"
        ).evaluate_all(
            """options => options
                .map(o => o.textContent.trim())
                .filter(text =>
                    text.length > 0 &&
                    text !== 'Select test centre location'
                )
            """
        )

        print(
            f"\nFound {len(centres)} test centres.",
            flush=True
        )

        print(
            f"Already completed: {len(completed)}",
            flush=True
        )

        for index, name in enumerate(centres, 1):

            if name.casefold() in completed:

                print(
                    f"\n[{index}/{len(centres)}] Skipping {name}",
                    flush=True
                )

                continue

            print(
                f"\n[{index}/{len(centres)}] Checking {name}",
                flush=True
            )

            success = False

            for attempt in range(1, MAX_RETRIES + 1):

                try:

                    print(
                        f"  Attempt {attempt}/{MAX_RETRIES}",
                        flush=True
                    )

                    result = await select_centre(
                        page,
                        name
                    )

                    # Replace previous result.
                    results = [
                        r for r in results
                        if r["Test Centre"].casefold()
                        != name.casefold()
                    ]

                    results.append(result)

                    completed.add(name.casefold())

                    save_results(results)

                    print(
                        f"  SUCCESS: "
                        f"{result['Estimated Invitation Date']} "
                        f"| {result['Waiting Time (Weeks)']} weeks",
                        flush=True
                    )

                    success = True
                    break

                except Exception as error:

                    print(
                        f"  Attempt failed: {error}",
                        flush=True
                    )

                    try:

                        print(
                            "  Displayed centre:",
                            (
                                await page.locator(
                                    "#lbl-tc-testcentre"
                                ).inner_text()
                            ).strip(),
                            flush=True
                        )

                        print(
                            "  Displayed date:",
                            (
                                await page.locator(
                                    "#lbl-tc-expectedinvite"
                                ).inner_text()
                            ).strip(),
                            flush=True
                        )

                        await page.screenshot(
                            path=f"error_{index}_{attempt}.png",
                            full_page=True
                        )

                    except Exception:
                        pass

                    await page.wait_for_timeout(2000)

            if not success:

                print(
                    f"  FAILED: {name}",
                    flush=True
                )

                results = [
                    r for r in results
                    if r["Test Centre"].casefold()
                    != name.casefold()
                ]

                results.append({
                    "Test Centre": name,
                    "Estimated Invitation Date": "ERROR",
                    "Waiting Time (Weeks)": "",
                    "Last Model Update": "Failed after retries"
                })

                save_results(results)

            # Keep reports updated during execution too.
            save_markdown(results)

        # Sort successful results by shortest waiting time.
        results.sort(
            key=lambda r: (
                r["Waiting Time (Weeks)"] == "",
                int(r["Waiting Time (Weeks)"])
                if str(r["Waiting Time (Weeks)"]).isdigit()
                else 999999
            )
        )

        save_results(results)
        save_markdown(results)

        successful = sum(
            r["Estimated Invitation Date"] != "ERROR"
            for r in results
        )

        print("\n" + "=" * 70)
        print("RSA WAITING TIME RANKINGS")
        print("=" * 70)

        for i, r in enumerate(results, 1):

            print(
                f"{i:02d}. {r['Test Centre']:<35}"
                f"{r['Estimated Invitation Date']:<15}"
                f"{r['Waiting Time (Weeks)']} weeks"
            )

        print("\n" + "=" * 70)
        print(f"Successful: {successful}/{len(centres)}")
        print(f"Failed: {len(centres) - successful}")
        print(f"CSV: {OUTPUT}")
        print(f"Markdown: {MARKDOWN_OUTPUT}")
        print("=" * 70)

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())

