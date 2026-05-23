# GitHub App setup

This is the recommended production deployment.

## 1. Create the App

Visit `https://github.com/settings/apps/new` (or for an org,
`https://github.com/organizations/<org>/settings/apps/new`).

- **Name**: `ArgusAI` (or anything unique).
- **Homepage URL**: any URL.
- **Webhook URL**: `https://<your-host>/webhooks/github`
- **Webhook secret**: generate a long random string and save it as
  `GITHUB_WEBHOOK_SECRET` in your `.env`.
- **SSL verification**: enabled.

### Permissions

| Permission | Access | Why |
|---|---|---|
| Repository → Contents | Read | Fetch file content at SHA |
| Repository → Metadata | Read | Repo metadata |
| Repository → Pull requests | Read & write | List PR files, POST reviews |
| Repository → Checks | Read & write | (Optional) Native check-run output |

### Events to subscribe to

- `Pull request`

### Where can this be installed?

- For self-hosted single-user: "Only on this account".
- For public OSS: "Any account".

## 2. Provision the private key

After creating the App, GitHub shows a `Private keys` section. Click
**Generate a private key**; you'll download a `*.pem` file. **This is your
only chance to download it.** Store it somewhere your container can read,
e.g. `./secrets/github-app.pem`, and:

```bash
echo "GITHUB_APP_ID=<app id from the App page>" >> .env
echo "GITHUB_APP_PRIVATE_KEY_PATH=./secrets/github-app.pem" >> .env
```

In Kubernetes, paste the PEM into the `GITHUB_APP_PRIVATE_KEY` field of
`k8s/secret.example.yaml` (newlines preserved) and apply.

## 3. Install the App on a repository

On the App page → **Install App** → pick the repo(s) → install.

GitHub will deliver a `ping` webhook immediately. You should see:
`{"pong": true}` from ArgusAI in the App's **Advanced** → **Recent Deliveries**.

## 4. Open a PR

Open any pull request. Within a few seconds you should see:

1. ArgusAI's status (pending) on the PR.
2. After the crew finishes (typically 30-90s), a review comment posted with
   either `Approved`, `Comments`, or `Changes requested`.

## 5. (Optional) Add per-repo coding standards

Drop a `.argus/standards.md` in the repo. The seed script ingests its
contents into the repo's ChromaDB collection on next review. The
synthesizer queries the collection for context when phrasing comments.

## Troubleshooting

- **`webhook_signature_invalid`**: the `GITHUB_WEBHOOK_SECRET` env doesn't
  match the secret you set on the App page. Rotate one to match.
- **`installation_token_exchange_failed`**: the PEM is wrong / corrupted.
  Re-download the private key from the App page and update
  `GITHUB_APP_PRIVATE_KEY_PATH`.
- **Reviews never post**: check `docker compose logs worker` for the
  Celery task output. The most common cause is a missing `OPENAI_API_KEY`.