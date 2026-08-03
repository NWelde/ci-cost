# Pricing feature design choices. 

Here are the tree of design choices I made for this feature. This is your source of truth when building the pricing feature. 

## What is pricing feature

Pricing feature is the feature that allows ci-cost to firsty, scrape the website of vendors finds the pricing values. then me as the developer
fact check each of the values from the vendors manually. The way this tool is built is that its a maintainer only tool. That means I have acess to it 
and im the one who rechecks the values. 

Input:
    A list of vendors we are looking at and their website url for the pricing page 
Output:
    A md of all the current pricing data from the given list of vendors. for now we are not conserned with different pricing plans and such we are comparing all base pricing plans  

## List of sub features:

- Scraper 
    A scraper the pricing data for all the vendors 
    For scraping im using a tool like firecrawler i dont want to build my own tool

- Diff functionality 
    A Diff functionality that compares the last previous verified scrape to a new scrape then writes a into a new git branch then doesa  pr to propose to change the current pricing.



Ideas for V2:
    We can add dynamic sizing for our users. meaning based on the current ci complexity they have we can run a specific plan for the vendors 
    then show them what their workflow would have costed for those vendors 
