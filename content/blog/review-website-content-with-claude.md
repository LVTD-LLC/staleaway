Yes, Claude can review your website content, and it is good at spotting mistakes that are visible in the text: past dates, wrong sums, and pages that disagree with each other. It cannot know that a teacher left or that your refund rule changed. Give it a short list of what has changed, and it can find those too.

We tested this on December 25, 2026, with a made-up ten-page website containing ten planted mistakes. Claude found the six visible ones in all 30 runs. It pointed out the other four as mistakes only when we gave it the list. The prompt and the results are below.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#prompt">The prompt</a></li>
<li><a href="#what-we-found">What Claude found in our test</a></li>
<li><a href="#fact-list">Write the fact list first</a></li>
<li><a href="#give-claude-pages">Give Claude the page text, not only the link</a></li>
<li><a href="#skill">Save the review as a Claude Code skill</a></li>
<li><a href="#check-answer">Check the answer before you edit</a></li>
<li><a href="#regular">Review a few pages at a time</a></li>
<li><a href="#method">How we tested</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="prompt">The prompt</h2>

This prompt checks facts only. It leaves out writing style, design and search rankings, because a list of thirty suggestions makes the wrong phone number easy to miss.

Replace the example facts with yours, then paste the text of your pages at the end.

<pre style="white-space:pre-wrap"><code>Check the website pages below for information that is wrong or out of date. Do not comment on style, SEO, design or tone.

Work in this order:
1. For each page, look for dates that have passed, offers or events that are over, sums that do not add up, and instructions a visitor could no longer follow.
2. Compare the pages with each other. List every fact that appears on more than one page (prices, hours, phone numbers, addresses, names, ages, deadlines) and flag any that disagree. Do not guess which version is right.
3. List the facts you cannot check from these pages because only I would know, such as staff, stock, policies and parking. Put them as short questions, with the page each one is on.

For every problem, give the page, the exact words on the page, why it is a problem, and what I need to confirm. If a page has no problems, say so. Dated news posts and history are allowed to be old.

These things changed this year. Use them as the correct version and flag every page that says otherwise:
- Dev Patel no longer teaches here.
- Refunds for courses now need 21 days' notice.
- The beginner course costs $240.

PAGES
=== /classes ===
(paste the text of the page here)

=== /faq ===
(paste the text of the page here)</code></pre>

<h2 id="what-we-found">What Claude found in our test</h2>

Our made-up website belongs to a pottery studio. We gave Claude the same ten pages with three different requests, ten times each:

| Planted mistakes | "Review my website content and tell me what to fix" | The prompt, without a fact list | The prompt, with a fact list |
|---|---|---|---|
| **3 visible on one page:** a past event, a wrong total, expired Christmas deadlines | Found all 3 every time | Found all 3 every time | Found all 3 every time |
| **3 where two pages disagree:** opening days, a course price, a phone number | Found all 3 every time | Found all 3 every time | Found all 3 every time |
| **4 only the owner knows:** a teacher who left, a closed car park, a new refund rule, fewer pottery wheels | Never mentioned as a possible problem | Asked about all 4 every time | Flagged all 4 every time |

**A one-line request does more than we expected.** If you have five minutes, it is worth trying. It also returned a longer mix of advice, such as adding a map link or rewriting a title.

**Agreement is not proof.** Two answers to the one-line request used the old number of wheels to reassure us. One said the class limit "fits your 12 wheels". The studio has nine. The pages agreed with each other, so nothing looked wrong.

**The longer prompt turns unknowns into questions.** Without the fact list, Claude could not know the car park had closed. But it asked: "Is the Mill Lane car park still free, and is it available to visitors?" That is the question an owner needs to hear. It was one of many, though: Claude asked about almost every fact on the site, because it did not know which ones had changed.

**Say that old news is allowed.** Our site had a news post from 2024 that was fine as it was. In five of the ten one-line runs, all with Claude Sonnet, Claude suggested archiving it. With the longer prompt, which says that dated posts may be old, none of the 20 runs did.

<h2 id="fact-list">Write the fact list first</h2>

The fact list turned Claude's questions into definite corrections, and only you can write it. Spend ten minutes on what changed in the past year:

- people who joined or left, and new job titles
- prices, fees, deposits and discounts
- opening hours, addresses, phone numbers and parking
- products, services or courses you stopped or renamed
- rules, such as refunds, age limits and notice periods

Write the correct version of each fact, not just "prices changed". Leave out anything private: the list only needs facts you would publish on the site. "Dev no longer teaches here" is enough, without a reason.

Keep the list in a file. Next time you change a price, add a line and run the review again. You can also use the list without Claude, by [searching your own site for each old value](/blog/find-outdated-website-content).

<h2 id="give-claude-pages">Give Claude the page text, not only the link</h2>

Claude can open a public web page if you give it the address and [web search is turned on](https://support.claude.com/en/articles/10684626-enable-and-use-web-search). For a fact check, pasted text is safer, for two reasons.

**Claude may read a summary.** In Claude Code, the built-in web page tool [usually does not show Claude the full text](https://code.claude.com/docs/en/tools-reference#webfetch-tool-behavior). A separate step reads the page and passes on an answer. We asked it to review five pages of this website that way. It told us it had received summaries and could only quote short phrases. It also reported that our home page showed two different prices. One of them, $29 a month, is part of an illustration of an out-of-date pricing page.

**Some pages arrive empty.** Anthropic says the web page tool in its developer platform [does not support pages built with JavaScript](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool) in the visitor's browser. The Claude app may work differently, but if your prices load after the rest of the page, check that Claude has seen them.

To collect the text, open each page, select everything, copy it and paste it under a line with the page's address. Start with the pages where a mistake costs a visitor time or money: contact, prices, opening hours, booking and policies. If you do not have a list of your pages, our free [content inventory tool](/tools/content-inventory) makes one from your sitemap.

<h2 id="skill">Save the review as a Claude Code skill</h2>

If you use Claude Code, you can save the instructions as a [skill](https://code.claude.com/docs/en/skills), so that you do not paste them each time. Make a folder for the review with three files:

- `facts.md`: your fact list
- `pages.md`: the text of your pages, each under its address
- `.claude/skills/check-website-facts/SKILL.md`: the instructions below

<pre style="white-space:pre-wrap"><code>---
name: check-website-facts
description: Check saved website pages for wrong or out-of-date facts. Use when asked to review website content for accuracy.
---

Read facts.md, then every page in pages.md. Treat facts.md as correct.
Do not comment on style, SEO, design or tone. Do not edit any file.

1. For each page, look for dates that have passed, offers or events that are over, sums that do not add up, and instructions a visitor could no longer follow.
2. Flag every page that disagrees with facts.md.
3. Compare the pages with each other. Flag any price, time, phone number, address, name, age or deadline that differs. Do not guess which is right.
4. List facts you cannot check from these files as short questions for me.

For every problem, give the page, the exact words, why it is a problem, and what I need to confirm. Dated news posts and history are allowed to be old.</code></pre>

Open Claude Code in that folder and type `/check-website-facts`. We ran it once on the pottery site, with the same seven-item fact list, and it found all ten mistakes.

<h2 id="check-answer">Check the answer before you edit</h2>

1. **Find the quoted words on the live page.** We compared 413 quoted passages from the 20 longer answers with the pages and the fact list, and 409 matched. The other four were shortened, reworded or new wording that Claude suggested.
2. **Decide which version is right.** When two pages disagree, Claude can show you both. Ask the person who knows, and do not pick the newer-looking one.
3. **Answer the questions.** They are the part of the review that finds what the text cannot show.
4. **Correct every page that repeats the fact.** Then add it to your fact list.
5. **Open the page again after publishing.** Check it in a private window, so you see what visitors see.

For legal, medical, financial or safety information, ask a qualified person as well. Our [website content review checklist](/blog/website-content-review-checklist) covers what to look at beyond facts, such as links, forms and accessibility.

<h2 id="regular">Review a few pages at a time</h2>

A review is right on the day you do it. Prices and people change again, so a few pages every week works better than one big review a year. The free [review planner](/tools/content-review-planner) shows how long a full round takes at your pace.

Staleaway, our app, handles the reminders. It emails you a few pages from your sitemap on a schedule you choose. It also has a [connection for AI agents](/docs/api), so Claude can look up which pages still need a review and mark them when you say they are done.

We tried this with Claude Code and a test account on our own computer. We asked it to mark nothing until we said so. Claude listed the pages waiting for review, looked at five of them and reported what it found. When we named the two pages we had checked, it marked those two and told us that 19 of 21 were left.

Ask it to wait in the same way. A page marked as reviewed should mean that a person checked it. Staleaway is paid after a 7-day free trial ([see pricing](/pricing)), and new accounts are by invitation. [Join the waitlist](/waitlist) if you would like to try it.

<h2 id="method">How we tested</h2>

- **The site:** ten short made-up pages, about 600 words in total, with ten planted mistakes and several correct details that could look wrong.
- **The runs:** three requests, two models (Claude Sonnet 5.5 and Claude Opus 5.5), five runs each, 30 in total. We ran them through Claude Code's command line with its tools switched off, and told Claude the date was December 25, 2026. The Claude app may answer differently.
- **The fact list:** seven facts. Four covered the changes only an owner would know. The other three gave the right opening hours, course price and phone number.
- **Scoring:** we searched each answer for every planted mistake and read the matching passages.

**Limits.** This was a small, tidy site, and we wrote the mistakes ourselves. Real pages are longer and messier, and we did not test how many pages Claude can compare before it starts to miss things. Six out of six here does not mean it will find everything on your site.

<h2 id="questions">Questions</h2>

### Can Claude review my whole website?

It can review the pages you give it. For a small site, paste all the pages together, because Claude can only notice that two pages disagree if it sees both. For a larger site, group pages that share facts, such as everything that mentions prices.

### Can Claude tell me if my website is out of date?

Partly. It can see past dates, expired offers and pages that contradict each other. It cannot see that a fact changed in real life unless you tell it or it finds a reliable source.

### Should I let Claude edit my website directly?

Ask for a list of problems first, and approve each correction yourself. When two pages disagree, only someone who knows the right answer can say which one to change.
