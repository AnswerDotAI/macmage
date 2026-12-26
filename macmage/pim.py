r"""Async access to macOS Contacts, Calendar events, and Reminders through Imp's permission grants.

Every store query runs blocking Cocoa calls on a worker thread via `athreaded` so awaiting them never stalls hotkeys. Grant Imp access once with `Imp --grant contacts,calendars,reminders`. All functions raise `ImpError` when run outside Imp or without the corresponding grant, and `del_event` / `del_reminder` raise `ValueError` for unknown IDs.
"""
# - order: 6
# - title: Contacts, calendars, and reminders

from datetime import datetime, timedelta

from fastcore.utils import *
from fastcore.aio import athreaded
from fastcocoa import wait_cb
from fastcocoa.contacts import (CNContact, CNContactEmailAddressesKey, CNContactFamilyNameKey, CNContactGivenNameKey,
    CNContactOrganizationNameKey, CNContactPhoneNumbersKey, CNContactStore)
from fastcocoa.eventkit import EKEvent, EKEventStore, EKReminder
from fastcocoa.foundation import NSCalendar, NSCalendarUnitDay, NSCalendarUnitHour, NSCalendarUnitMinute, NSCalendarUnitMonth, NSCalendarUnitYear, NSDate

from .imp import need

__all__ = ['contacts', 'contact', 'events', 'add_event', 'del_event', 'reminders', 'add_reminder', 'del_reminder']

_ckeys = [CNContactGivenNameKey, CNContactFamilyNameKey, CNContactOrganizationNameKey,
    CNContactPhoneNumbersKey, CNContactEmailAddressesKey]


def _cndict(c):
    name = f'{c.givenName} {c.familyName}'.strip() or c.organizationName
    return dict(name=name, org=c.organizationName, emails=[o.value for o in c.emailAddresses],
        phones=[o.value.stringValue for o in c.phoneNumbers])


"""## Contacts"""

@athreaded
def contacts(
    name:str, # Name substring to match, as the Contacts search field does
)->list[dict]: # Matching contact dicts with keys `name`, `org`, `phones`, and `emails`
    "Return contacts matching `name` using Imp's `contacts` grant."
    need('contacts')
    pred = CNContact.predicateForContacts(matchingName=name)
    return CNContactStore().unifiedContacts(matching=pred, keysToFetch=_ckeys).map(_cndict)


async def contact(
    name:str, # Name substring to match; the first match wins
)->dict|None: # First matching contact dict, or `None` if none match
    "Return the first contact matching `name`, or `None`."
    return first(await contacts(name))


"""## Calendar events"""

def _event_store(grant):
    need(grant)
    return EKEventStore()


def _evdict(e): return dict(id=e.eventIdentifier, title=e.title, start=e.startDate, end=e.endDate, cal=e.calendar.title)


@athreaded
def events(
    days:float=7, # How many days ahead from now to query
)->list[dict]: # Event dicts with keys `id`, `title`, `start`, `end`, and `cal`
    "Return calendar events from now through `days` ahead using Imp's `calendars` grant."
    s = _event_store('calendars')
    pred = s.predicateForEvents(startDate=NSDate.date(), endDate=NSDate(timeIntervalSinceNow=days*86400), calendars=None)
    return s.events(matching=pred).map(_evdict)


@athreaded
def add_event(
    title:str, # Event title
    start:datetime, # Event start timestamp
    end:datetime=None, # Event end timestamp; defaults to one hour after `start`
    notes:str=None, # Optional notes body
)->str: # Identifier of the saved event (for `del_event`)
    "Add an event to the default calendar and return its identifier."
    s = _event_store('calendars')
    ev = EKEvent(eventStore=s, title=title, startDate=start, endDate=end or start+timedelta(hours=1), calendar=s.defaultCalendarForNewEvents)
    if notes: ev.notes = notes
    s.save(ev, span='thisEvent')
    return ev.eventIdentifier


@athreaded
def del_event(
    id:str, # Event identifier from `events` or `add_event`
)->None:
    "Remove an event from its calendar."
    s = _event_store('calendars')
    ev = req(s.eventWithIdentifier(id), f'no event {id}')
    s.remove(ev, span='thisEvent')


"""## Reminders"""

def _rmdict(r):
    due = r.dueDateComponents
    return dict(id=r.calendarItemIdentifier, title=r.title, done=r.completed,
        due=NSCalendar.currentCalendar().dateFromComponents(due) if due is not None else None)


@athreaded
def reminders(
    done:bool=False, # Return completed reminders instead of open ones
)->list[dict]: # Reminder dicts with keys `id`, `title`, `done`, and `due`
    "Return reminders across all lists using Imp's `reminders` grant."
    s = _event_store('reminders')
    if done: pred = s.predicateForCompletedReminders(withCompletionDateStarting=None, ending=None, calendars=None)
    else: pred = s.predicateForIncompleteReminders(withDueDateStarting=None, ending=None, calendars=None)
    got, = wait_cb(s.fetchReminders, matching=pred, completion=...)
    return (got or L()).map(_rmdict)


@athreaded
def add_reminder(
    title:str, # Reminder title
    due:datetime=None, # Optional due timestamp
    notes:str=None, # Optional notes body
)->str: # Identifier of the saved reminder (for `del_reminder`)
    "Add a reminder to the default list and return its identifier."
    s = _event_store('reminders')
    r = EKReminder(eventStore=s, title=title, calendar=s.defaultCalendarForNewReminders)
    if notes: r.notes = notes
    if due:
        units = NSCalendarUnitYear|NSCalendarUnitMonth|NSCalendarUnitDay|NSCalendarUnitHour|NSCalendarUnitMinute
        r.dueDateComponents = NSCalendar.currentCalendar().components(units, fromDate=due)
    s.save(r, commit=True)
    return r.calendarItemIdentifier


@athreaded
def del_reminder(
    id:str, # Reminder identifier from `reminders` or `add_reminder`
)->None:
    "Remove a reminder from its list."
    s = _event_store('reminders')
    r = req(s.calendarItemWithIdentifier(id), f'no reminder {id}')
    s.remove(r, commit=True)
