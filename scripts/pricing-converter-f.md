# Pricing converter feature

What is this feature:
    This feature is a script that takes in the pricing data from pricing_vendore.json and the github data 
    puts them together into a table of what your ci costs now vs what it would cost on different vendors 

## Data model:

takes in references/pricing-data.md outputs a markdown table. details of table in design.md

## Non goals:
- We are currently ignoring vendors that have a seat per person or per team fee and not minute pricing 
- There is a machine sizing issue i observed. for example the way github actions prices their machines and what those machines are will be different froms starslings. we will deal with this on v2 


