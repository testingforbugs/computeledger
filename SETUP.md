# Setup

The site fetches VPS and GPU prices every day, finds price changes, and writes a weekly report. A free GitHub
Actions job runs it all, so your computer doesn't need to be on.

## Your steps

### 1. Accounts (about 20 minutes)
1. **Dedicated email.** Make a new email account just for this site.
2. **Dedicated GitHub account** using that email. Turn on 2FA (Settings → Password and authentication).
   A separate account keeps the site apart from your personal identity.
3. **New repository** on that account. It must be **public**, since GitHub Pages is free only for public repos.
   Leave it empty: no README, no license.
4. **Pages setting:** Settings → Pages → Source: **GitHub Actions**.

### 2. Let me push the code
In a terminal, sign in to GitHub yourself (`gh auth login`, then choose the browser login) as the new account.
Then send me the repo name. I'll commit and push. The first run takes about 2 minutes, and the site goes live at
`https://<account>.github.io/<repo>/`.

### 3. Affiliate programs (after the site is live)
Most programs review your site before approving you, so apply once it's up. Use the dedicated email.
- Vultr, DigitalOcean, Akamai/Linode, Hetzner, Vast.ai, plus any others I find. Before you apply,
  I'll check each one's current terms on its own page.
- Each program will ask for your payout details and a tax form (W-9). Enter those yourself; never send them to me.
- Paste the affiliate links into chat when you get them, and I'll add them to `config.json`.

### 4. Optional extras
- **More providers:** create **read-only** API tokens at DigitalOcean and Hetzner, then add them in the repo under
  Settings → Secrets and variables → Actions as `DIGITALOCEAN_TOKEN` and `HETZNER_TOKEN`. Paste them there,
  not into chat.
- **Custom domain** (about $10/year): looks more trustworthy and helps search ranking.
- **Name:** "ComputeLedger" is a placeholder. Choose your own and I'll change it.

### 5. Launch
Post the site in communities where it's genuinely useful, following each one's self-promotion rules. For
example: r/selfhosted, r/homelab, r/LocalLLaMA (for GPU prices), or Hacker News "Show HN". I'll draft the posts.

## Running it locally
```
python3 fetch.py    # save today's snapshot to data/
python3 build.py    # build the site into public/
python3 -m unittest discover -s tests
```

## Security notes
- Uses Python's standard library only: no third-party packages to compromise.
- GitHub Actions are pinned to exact commits, and each job gets only the permissions it needs.
- All provider data is HTML-escaped. A strict content security policy blocks third-party scripts.
- No IPs or host IDs from marketplace hosts are stored, only aggregate prices.
- Affiliate links are marked `rel="sponsored"`, and every page carries the FTC-required disclosure.
