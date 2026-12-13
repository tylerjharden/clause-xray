# Web

Next.js reader for the analysis bundle at the repository root. Set the Vercel project root to this directory. `npm test` and `npm run build` copy `../data` into `src/data` when that directory is present. A deployment that only has this directory uses the committed copy.

The page loads without an API key. A live Savant 1.4 call takes the key in the browser for that request and does not store it.
