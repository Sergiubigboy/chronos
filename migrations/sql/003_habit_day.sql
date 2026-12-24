-- A habit's plan can be moved to another day. `habit_day` remembers the day it was made for, so the original day
-- is not filled again and two occurrences may share a date.
ALTER TABLE plans ADD COLUMN habit_day TEXT;
UPDATE plans SET habit_day = day WHERE habit_id IS NOT NULL;
DROP INDEX ux_plans_habit_day;
CREATE UNIQUE INDEX ux_plans_habit_day ON plans(habit_id, habit_day) WHERE habit_id IS NOT NULL;
