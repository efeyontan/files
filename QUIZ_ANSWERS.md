# Quiz Answers

## Setup completed

- Crawled dataset generated from `http://127.0.0.1:8000/index.html`
- Raw storage file created at `google_in_a_day/data/storage/p.data`
- Search API exposed at `http://localhost:3600/search?query=<word>&sortBy=relevance`

## Answers

1. Raw storage file:

   `google_in_a_day/data/storage/p.data`

2. Word chosen:

   `python`

3. Three entries from the file:

   Entry 1: `python http://127.0.0.1:8000/index.html seed 0 4`

   Entry 2: `python http://127.0.0.1:8000/page2.html http://127.0.0.1:8000/index.html 1 2`

   Entry 3: `python http://127.0.0.1:8000/page3.html http://127.0.0.1:8000/index.html 1 1`

4. API query used:

   `GET http://localhost:3600/search?query=python&sortBy=relevance`

5. #1 result from API:

   - URL: `http://127.0.0.1:8000/index.html`
   - relevance_score: `1040`

6. Manual score calculations:

   - Entry 1 score: `( 4 x 10 ) + 1000 - ( 0 x 5 ) = 1040`
   - Entry 2 score: `( 2 x 10 ) + 1000 - ( 1 x 5 ) = 1015`
   - Entry 3 score: `( 1 x 10 ) + 1000 - ( 1 x 5 ) = 1005`

7. Does the highest manual score match the API's #1 result?

   `Yes`

8. Chain-of-Thought style enhancement:

   The process can be improved by breaking it into explicit reasoning steps: first crawl and persist every token with URL, origin, depth, and frequency; then validate which words appear across multiple URLs; next calculate a transparent relevance score for every matching row; after that sort results by score and compare the API output with a manual check. To make this stronger, the system could automatically log each reasoning step, filter noisy tokens such as URL fragments and numbers, normalize duplicate URLs, and generate a verification report showing the top matches, score formula inputs, and why the highest-ranked result won.
