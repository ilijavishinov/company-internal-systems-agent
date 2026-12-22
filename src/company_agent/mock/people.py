"""The invented company. The same people appear in every mock system."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

COMPANY = "Lumenta"
DOMAIN = "lumenta.example"

Role = Literal["ceo", "hr", "manager", "finance", "employee"]


@dataclass(frozen=True, slots=True)
class Person:
    first: str
    last: str
    title: str
    department: str
    role: Role
    manager: str | None
    location: str
    salary: int
    years: float
    skills: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def email(self) -> str:
        return email_of(f"{self.first}.{self.last}")


def email_of(local: str) -> str:
    return f"{local.lower()}@{DOMAIN}"


CEO, HR, ANA, GORAN = "viktor.stojanov", "elena.dimova", "ana.petrova", "goran.iliev"

# fmt: off
_ALL = [
    Person("Viktor", "Stojanov", "Chief Executive Officer", "Management", "ceo", None, "Skopje", 96000, 9.2),
    Person("Elena", "Dimova", "HR Manager", "People", "hr", CEO, "Skopje", 48000, 6.4),
    Person("Ana", "Petrova", "Delivery Manager", "Delivery", "manager", CEO, "Skopje", 58000, 5.1, ("project management", "scrum")),
    Person("Goran", "Iliev", "Engineering Manager", "Engineering", "manager", CEO, "Bitola", 66000, 7.8, ("java", "architecture")),
    Person("Nina", "Spasova", "Finance Officer", "Finance", "finance", CEO, "Skopje", 42000, 3.6),
    Person("Marko", "Nikolov", "Senior Backend Developer", "Engineering", "employee", GORAN, "Skopje", 54000, 4.7, ("python", "postgresql", "payments")),
    Person("Sara", "Kostova", "Frontend Developer", "Engineering", "employee", GORAN, "Skopje", 43000, 2.9, ("react", "typescript", "accessibility")),
    Person("Ivan", "Trajkov", "DevOps Engineer", "Engineering", "employee", GORAN, "Ohrid", 51000, 3.8, ("aws", "terraform", "kubernetes")),
    Person("Mila", "Georgieva", "QA Engineer", "Engineering", "employee", GORAN, "Skopje", 38000, 2.2, ("test automation", "playwright")),
    Person("Petar", "Angelov", "Backend Developer", "Engineering", "employee", GORAN, "Bitola", 45000, 3.1, ("java", "kafka")),
    Person("Jana", "Ristova", "Data Engineer", "Engineering", "employee", GORAN, "Skopje", 49000, 2.6, ("python", "sql", "airflow")),
    Person("Stefan", "Mitrev", "Backend Developer", "Engineering", "employee", GORAN, "Skopje", 46000, 1.9, ("python", "postgresql", "payments")),
    Person("Luka", "Jovanov", "Junior Developer", "Engineering", "employee", GORAN, "Ohrid", 26000, 0.6, ("javascript",)),
    Person("Teodora", "Pavlova", "UX Designer", "Design", "employee", ANA, "Skopje", 40000, 4.0, ("figma", "user research")),
    Person("Filip", "Markov", "Account Manager", "Sales", "employee", CEO, "Skopje", 44000, 2.4),
    Person("Kristina", "Todorova", "Recruiter", "People", "hr", HR, "Skopje", 33000, 1.3),
]
# fmt: on

PEOPLE: dict[str, Person] = {person.email: person for person in _ALL}

# Shown in the person picker, with what each of them is good for in a demo.
DEMO_USERS: dict[str, str] = {
    email_of(ANA): "Manages Helios and Orion. Sees contracts and budgets of both.",
    email_of("marko.nikolov"): "Developer on Helios. Sees own data and shared files.",
    email_of(HR): "HR. Sees salaries, absences and HR files.",
    email_of(CEO): "Sees everything.",
}


def manager_email(person: Person) -> str | None:
    return email_of(person.manager) if person.manager else None


def is_manager_of(viewer: Person, other: Person) -> bool:
    return manager_email(other) == viewer.email
