-- DESTRUCTIVE: drops every issued report card; the aggregates they were graded
-- from have been rebuilt since, so nothing can restore the grades as issued.
DROP TABLE IF EXISTS route_report_cards;
DROP TABLE IF EXISTS report_card_issues;
