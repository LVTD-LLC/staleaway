const assert = require("assert").strict;
const { capturePublicPageview, capturePublicToolOutcome, capturePublicWaitlistRequest, acquisitionReferrer, installPublicSignupClicks } = require("../src/analytics/public");
const UUID = "638b0b5b-6d96-4d65-b3e7-7c4668665620";
const PRIVATE = "private-synthetic-marker@example.invalid";

function fixture(overrides = {}) {
  const calls = [];
  const stored = new Map([
    ["ph_old_posthog", JSON.stringify({distinct_id: PRIVATE, $initial_current_url: PRIVATE})],
  ]);
  const win = {
    navigator: { userAgent: "ordinary-test-browser", webdriver: false },
    location: { origin: "https://staleaway.com", pathname: "/blog", search: "?next=" + PRIVATE, hash: "#" + PRIVATE },
    localStorage: { getItem: key => stored.get(key), setItem: (key, value) => stored.set(key, value) },
    crypto: { randomUUID: () => UUID },
    fetch: async (url, options) => { calls.push({url, options}); return {ok: true}; },
    ...overrides,
  };
  const doc = {
    cookie: "session=" + PRIVATE,
    referrer: "https://staleaway.com/accounts/password/reset/key/" + PRIVATE,
    title: PRIVATE,
    getElementById: () => ({textContent: JSON.stringify({api_key: "synthetic-project-key", url: "https://staleaway.com/blog", signup_path: "/waitlist"})}),
  };
  return {win, doc, calls, stored};
}

(async () => {
  let checks = 0;
  const f = fixture();
  assert.equal(await capturePublicPageview(f.win, f.doc), true);
  const event = JSON.parse(f.calls[0].options.body);
  assert.equal(event.event, "$pageview");
  assert.equal(event.distinct_id, UUID);
  assert.equal(event.properties.$current_url, "https://staleaway.com/blog");
  assert.equal(event.properties.acquisition_referrer, "direct_or_internal");
  assert.equal(JSON.stringify(f.calls).includes(PRIVATE), false);
  assert.equal(f.calls[0].options.credentials, "omit");
  assert.equal(f.calls[0].options.referrerPolicy, "no-referrer");
  assert.deepEqual(Object.keys(event.properties).sort(), [
    "$current_url", "$geoip_disable", "$host", "$pathname", "$process_person_profile",
    "acquisition_referrer", "is_known_bot", "is_qa", "measurement_version",
  ].sort());
  checks++;

  await capturePublicPageview(f.win, f.doc);
  assert.equal(JSON.parse(f.calls[1].options.body).distinct_id, event.distinct_id);
  f.stored.set("staleaway_public_visitor_v1", PRIVATE);
  await capturePublicPageview(f.win, f.doc);
  assert.equal(JSON.parse(f.calls[2].options.body).distinct_id, UUID);
  checks++;

  for (const url of ["https://staleaway.com/accounts/login/", "https://staleaway.com/blog?token=" + PRIVATE, "https://staleaway.com/blog#" + PRIVATE, "https://elsewhere.invalid/blog"]) {
    const x = fixture();
    x.doc.getElementById = () => ({textContent: JSON.stringify({api_key: "test", url})});
    assert.equal(await capturePublicPageview(x.win, x.doc), false);
    assert.equal(x.calls.length, 0);
    checks++;
  }
  for (const mutate of [
    x => { x.doc.getElementById = () => null; },
    x => { x.doc.getElementById = () => ({textContent: "invalid-json"}); },
    x => { x.win.navigator.globalPrivacyControl = true; },
    x => { x.win.navigator.doNotTrack = "1"; },
    x => { x.win.localStorage.getItem = () => { throw Error("blocked"); }; },
    x => { x.win.crypto.randomUUID = undefined; },
  ]) {
    const x = fixture(); mutate(x);
    assert.equal(await capturePublicPageview(x.win, x.doc), false);
    assert.equal(x.calls.length, 0);
    checks++;
  }
  for (const ref of ["https://google.com/" + PRIVATE, "https://www.google.com/?q=" + PRIVATE]) {
    assert.equal(acquisitionReferrer(ref, "https://staleaway.com"), "google.com");
    checks++;
  }
  for (const ref of ["https://evilgoogle.com/", "https://google.com.evil.invalid/", "https://private-intranet.invalid/" + PRIVATE]) {
    assert.equal(acquisitionReferrer(ref, "https://staleaway.com"), "other_external");
    checks++;
  }
  const qa = fixture(); qa.win.navigator.webdriver = true; qa.win.navigator.userAgent = "HeadlessChrome";
  await capturePublicPageview(qa.win, qa.doc);
  assert.equal(JSON.parse(qa.calls[0].options.body).properties.is_qa, true);
  assert.equal(JSON.parse(qa.calls[0].options.body).properties.is_known_bot, true);
  const failure = fixture({fetch: async () => { throw Error("offline"); }});
  assert.equal(await capturePublicPageview(failure.win, failure.doc), false);
  checks += 2;

  function clickFixture() {
    const x = fixture();
    x.doc.addEventListener = (type, listener) => {
      assert.equal(type, "click"); x.click = listener;
    };
    x.event = (href = "https://staleaway.com/waitlist", overrides = {}) => ({
      isTrusted: true, defaultPrevented: false, button: 0,
      target: {closest: selector => { assert.equal(selector, "a[href]"); return {href, textContent: PRIVATE}; }},
      preventDefault: () => { throw Error("must not stop navigation"); },
      ...overrides,
    });
    return x;
  }
  const click = clickFixture();
  assert.equal(installPublicSignupClicks(click.win, click.doc), true);
  assert.equal(installPublicSignupClicks(click.win, click.doc), false);
  await capturePublicPageview(click.win, click.doc);
  click.click(click.event());
  await new Promise(resolve => setImmediate(resolve));
  const intent = JSON.parse(click.calls[1].options.body);
  assert.equal(intent.event, "public_signup_cta_clicked");
  assert.equal(intent.distinct_id, JSON.parse(click.calls[0].options.body).distinct_id);
  assert.equal(intent.properties.measurement_version, "public-cta-v1");
  assert.equal(intent.properties.$current_url, "https://staleaway.com/blog");
  assert.deepEqual(Object.keys(intent.properties).sort(), Object.keys(event.properties).sort());
  assert.equal(JSON.stringify(click.calls).includes(PRIVATE), false);
  assert.equal(click.calls[1].options.credentials, "omit");
  assert.equal(click.calls[1].options.referrerPolicy, "no-referrer");
  assert.equal(click.calls[1].options.keepalive, true);
  checks++;

  for (const href of ["/accounts/login/", "/review-page/private/", "/waitlist?next=" + PRIVATE,
    "/waitlist#" + PRIVATE, "https://elsewhere.invalid/waitlist", "javascript:alert(1)",
    "https://user:secret@staleaway.com/waitlist"]) {
    const x = clickFixture(); installPublicSignupClicks(x.win, x.doc);
    x.click(x.event(href)); assert.equal(x.calls.length, 0); checks++;
  }
  for (const overrides of [{isTrusted: false}, {defaultPrevented: true}, {button: 1}, {button: 2},
    {target: {closest: () => null}}, {target: null}]) {
    const x = clickFixture(); installPublicSignupClicks(x.win, x.doc);
    x.click(x.event(undefined, overrides)); assert.equal(x.calls.length, 0); checks++;
  }
  for (const mutate of [
    x => { x.doc.getElementById = () => null; },
    x => { x.win.navigator.globalPrivacyControl = true; },
    x => { x.win.navigator.doNotTrack = "1"; },
    x => { x.win.doNotTrack = "1"; },
    x => { x.win.location.pathname = "/waitlist"; },
    x => { x.win.localStorage.getItem = () => { throw Error("blocked"); }; },
    x => { x.win.fetch = async () => { throw Error("offline"); }; },
  ]) {
    const x = clickFixture(); installPublicSignupClicks(x.win, x.doc); mutate(x);
    x.click(x.event()); await new Promise(resolve => setImmediate(resolve));
    assert.equal(x.calls.length, 0); checks++;
  }
  const qaClick = clickFixture(); qaClick.win.location.search = "?staleaway_qa=1&token=" + PRIVATE;
  installPublicSignupClicks(qaClick.win, qaClick.doc); qaClick.click(qaClick.event());
  const qaIntent = JSON.parse(qaClick.calls[0].options.body);
  assert.equal(qaIntent.properties.is_qa, true);
  assert.equal(JSON.stringify(qaIntent).includes(PRIVATE), false); checks++;
  for (const mutate of [
    x => { x.doc.getElementById = () => null; },
    x => { x.win.navigator.globalPrivacyControl = true; },
    x => { x.doc.getElementById = () => ({textContent: JSON.stringify({api_key: "test", url: "https://staleaway.com/blog", signup_path: "/review-page/private/"})}); },
  ]) {
    const x = clickFixture(); mutate(x);
    assert.equal(installPublicSignupClicks(x.win, x.doc), false);
    assert.equal(x.click, undefined); checks++;
  }
  function toolFixture(outcomeText, path = "/tools/sitemap-finder") {
    const x = fixture();
    x.win.location.pathname = path; x.win.location.search = ""; x.win.location.hash = "";
    x.doc.getElementById = id => {
      if (id === "public-analytics-config") return {textContent: JSON.stringify({api_key: "synthetic-project-key", url: "https://staleaway.com" + path, signup_path: "/waitlist"})};
      if (id === "public-tool-outcome") return outcomeText === null ? null : {textContent: outcomeText};
      return null;
    };
    return x;
  }
  for (const outcome of ["found", "not_found", "incomplete", "input_error", "unavailable"]) {
    const x = toolFixture(JSON.stringify(outcome));
    assert.equal(await capturePublicPageview(x.win, x.doc), true);
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), true);
    const page = JSON.parse(x.calls[0].options.body);
    const result = JSON.parse(x.calls[1].options.body);
    assert.equal(result.event, "public_tool_result_shown");
    assert.equal(result.distinct_id, page.distinct_id);
    assert.equal(result.properties.measurement_version, "public-tool-v1");
    assert.equal(result.properties.tool, "sitemap_finder");
    assert.equal(result.properties.tool_outcome, outcome);
    assert.equal(result.properties.$current_url, "https://staleaway.com/tools/sitemap-finder");
    assert.deepEqual(Object.keys(result.properties).sort(), [...Object.keys(page.properties), "tool", "tool_outcome"].sort());
    assert.equal(JSON.stringify(x.calls).includes(PRIVATE), false);
    assert.equal(x.calls[1].options.credentials, "omit");
    checks++;
  }
  for (const outcome of ["found", "partial", "not_found", "incomplete", "input_error", "unavailable"]) {
    const x = toolFixture(JSON.stringify(outcome), "/tools/content-inventory");
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), true);
    const result = JSON.parse(x.calls[0].options.body);
    assert.equal(result.properties.tool, "content_inventory");
    assert.equal(result.properties.tool_outcome, outcome);
    assert.equal(JSON.stringify(x.calls).includes(PRIVATE), false);
    checks++;
  }
  for (const outcome of ["found", "not_found", "incomplete", "input_error", "unavailable"]) {
    const x = toolFixture(JSON.stringify(outcome), "/tools/last-updated-checker");
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), true);
    const result = JSON.parse(x.calls[0].options.body);
    assert.equal(result.properties.tool, "last_updated_checker");
    assert.equal(result.properties.tool_outcome, outcome);
    assert.equal(JSON.stringify(x.calls).includes(PRIVATE), false);
    checks++;
  }
  for (const outcome of ["found", "not_found", "incomplete", "input_error", "unavailable"]) {
    const x = toolFixture(JSON.stringify(outcome), "/tools/website-text-search");
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), true);
    const result = JSON.parse(x.calls[0].options.body);
    assert.equal(result.properties.tool, "website_text_search");
    assert.equal(result.properties.tool_outcome, outcome);
    assert.equal(JSON.stringify(x.calls).includes(PRIVATE), false);
    checks++;
  }
  {
    const x = toolFixture(JSON.stringify("partial"));
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), false);
    assert.equal(x.calls.length, 0); checks++;
  }
  for (const [text, path] of [
    [null, "/tools/sitemap-finder"], ["invalid-json", "/tools/sitemap-finder"],
    [JSON.stringify("example.com"), "/tools/sitemap-finder"], [JSON.stringify(PRIVATE), "/tools/sitemap-finder"],
    [JSON.stringify({outcome: "found"}), "/tools/sitemap-finder"], [JSON.stringify("found"), "/blog"],
  ]) {
    const x = toolFixture(text, path);
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), false);
    assert.equal(x.calls.length, 0); checks++;
  }
  for (const mutate of [
    x => { x.win.navigator.globalPrivacyControl = true; },
    x => { x.win.navigator.doNotTrack = "1"; },
    x => { x.win.location.pathname = "/waitlist"; },
    x => { x.win.fetch = async () => { throw Error("offline"); }; },
  ]) {
    const x = toolFixture(JSON.stringify("found")); mutate(x);
    assert.equal(await capturePublicToolOutcome(x.win, x.doc), false);
    checks++;
  }
  function receiptFixture(receiptText, path = "/waitlist") {
    const x = toolFixture(null, path);
    const config = x.doc.getElementById;
    x.win.location.search = "?joined=1&email=" + PRIVATE;
    x.doc.getElementById = id => id === "public-waitlist-receipt"
      ? (receiptText === null ? null : {textContent: receiptText}) : config(id);
    return x;
  }
  for (const placement of ["landing-hero", "landing-footer", "waitlist"]) {
    const x = receiptFixture(JSON.stringify(placement));
    assert.equal(await capturePublicPageview(x.win, x.doc), true);
    assert.equal(await capturePublicWaitlistRequest(x.win, x.doc), true);
    const page = JSON.parse(x.calls[0].options.body);
    const request = JSON.parse(x.calls[1].options.body);
    assert.equal(request.event, "public_waitlist_request_accepted");
    assert.equal(request.distinct_id, page.distinct_id);
    assert.equal(request.properties.measurement_version, "public-waitlist-v1");
    assert.equal(request.properties.form_placement, placement);
    assert.equal(request.properties.$current_url, "https://staleaway.com/waitlist");
    assert.deepEqual(Object.keys(request.properties).sort(), [...Object.keys(page.properties), "form_placement"].sort());
    assert.equal(JSON.stringify(x.calls).includes(PRIVATE), false);
    assert.equal(x.calls[1].options.credentials, "omit");
    assert.equal(x.calls[1].options.referrerPolicy, "no-referrer");
    checks++;
  }
  for (const [text, path] of [
    [null, "/waitlist"], ["invalid-json", "/waitlist"], [JSON.stringify(PRIVATE), "/waitlist"],
    [JSON.stringify({placement: "waitlist"}), "/waitlist"], [JSON.stringify("waitlist"), "/blog"],
  ]) {
    const x = receiptFixture(text, path);
    assert.equal(await capturePublicWaitlistRequest(x.win, x.doc), false);
    assert.equal(x.calls.length, 0); checks++;
  }
  for (const mutate of [
    x => { x.win.navigator.globalPrivacyControl = true; },
    x => { x.win.navigator.doNotTrack = "1"; },
    x => { x.win.fetch = async () => { throw Error("offline"); }; },
  ]) {
    const x = receiptFixture(JSON.stringify("waitlist")); mutate(x);
    assert.equal(await capturePublicWaitlistRequest(x.win, x.doc), false);
    assert.equal(x.calls.length, 0); checks++;
  }
  console.log(`${checks} public analytics regression cases passed (mocked network).`);
})().catch(error => { console.error(error); process.exitCode = 1; });
