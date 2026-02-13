"""
Template engine for cold email personalization.

Supports variable substitution ({{variableName}}), fallback values
({{variableName|fallback}}), conditional blocks ({% if var %}...{% endif %}),
and spintax processing.
"""

import re
from typing import Dict, List, Optional

from app.utils.spintax import process_spintax


# Default sample data used for template previews when no data is provided
DEFAULT_SAMPLE_DATA: Dict[str, str] = {
    "firstName": "John",
    "lastName": "Doe",
    "email": "john.doe@example.com",
    "company": "Acme Corp",
    "title": "VP of Sales",
    "city": "San Francisco",
    "state": "California",
    "country": "United States",
    "website": "https://acme.com",
    "phone": "(555) 123-4567",
    "industry": "Technology",
    "companySize": "50-200",
    "custom1": "Custom Value 1",
    "custom2": "Custom Value 2",
}

# Pattern for {{variableName}} or {{variableName|fallback}}
_VAR_PATTERN = re.compile(r"\{\{(\w+)(?:\|([^}]*))?\}\}")

# Pattern for conditional blocks: {% if variableName %}...{% endif %}
_COND_PATTERN = re.compile(
    r"\{%\s*if\s+(\w+)\s*%\}(.*?)\{%\s*endif\s*%\}", re.DOTALL
)

# Pattern for negative conditional blocks: {% if not variableName %}...{% endif %}
_NEG_COND_PATTERN = re.compile(
    r"\{%\s*if\s+not\s+(\w+)\s*%\}(.*?)\{%\s*endif\s*%\}", re.DOTALL
)


class TemplateEngine:
    """Render email templates with variable substitution, conditionals, and spintax."""

    def render(
        self,
        template: str,
        variables: Dict[str, str],
        fallbacks: Optional[Dict[str, str]] = None,
    ) -> str:
        """Render a template with variable substitution and spintax.

        Processing order:
        1. Evaluate conditional blocks ({% if var %}...{% endif %})
        2. Replace {{variableName}} / {{variableName|fallback}} placeholders
        3. Process spintax {A|B|C}

        Args:
            template: The template string containing placeholders.
            variables: Dict mapping variable names to their values.
            fallbacks: Optional dict of default fallback values per variable.

        Returns:
            Fully rendered string with all placeholders resolved.
        """
        if not template:
            return template

        fallbacks = fallbacks or {}
        # Normalize variable keys to handle case variations
        normalized: Dict[str, str] = {}
        for key, value in variables.items():
            normalized[key] = str(value) if value is not None else ""
            normalized[key.lower()] = str(value) if value is not None else ""

        result = template

        # Step 1: Process negative conditional blocks first
        result = self._process_negative_conditionals(result, normalized)

        # Step 2: Process positive conditional blocks
        result = self._process_conditionals(result, normalized)

        # Step 3: Replace variable placeholders
        result = self._substitute_variables(result, normalized, fallbacks)

        # Step 4: Process spintax
        result = process_spintax(result)

        # Step 5: Clean up extra whitespace from removed conditionals
        result = re.sub(r"\n{3,}", "\n\n", result)

        return result

    def _process_conditionals(self, text: str, variables: Dict[str, str]) -> str:
        """Evaluate {% if var %}...{% endif %} blocks."""

        def _eval_condition(match: re.Match) -> str:
            var_name = match.group(1)
            content = match.group(2)
            value = variables.get(var_name, "") or variables.get(var_name.lower(), "")
            if value and value.strip():
                return content
            return ""

        return _COND_PATTERN.sub(_eval_condition, text)

    def _process_negative_conditionals(
        self, text: str, variables: Dict[str, str]
    ) -> str:
        """Evaluate {% if not var %}...{% endif %} blocks."""

        def _eval_neg_condition(match: re.Match) -> str:
            var_name = match.group(1)
            content = match.group(2)
            value = variables.get(var_name, "") or variables.get(var_name.lower(), "")
            if not value or not value.strip():
                return content
            return ""

        return _NEG_COND_PATTERN.sub(_eval_neg_condition, text)

    def _substitute_variables(
        self,
        text: str,
        variables: Dict[str, str],
        fallbacks: Dict[str, str],
    ) -> str:
        """Replace {{var}} and {{var|default}} placeholders."""

        def _replace_var(match: re.Match) -> str:
            var_name = match.group(1)
            inline_fallback = match.group(2)  # from {{var|fallback}} syntax

            # Look up value: variable dict -> fallbacks dict -> inline fallback -> empty
            value = variables.get(var_name, "") or variables.get(var_name.lower(), "")
            if value and value.strip():
                return value

            if var_name in fallbacks and fallbacks[var_name]:
                return fallbacks[var_name]

            if inline_fallback is not None:
                return inline_fallback

            return ""

        return _VAR_PATTERN.sub(_replace_var, text)

    def extract_variables(self, template: str) -> List[str]:
        """Extract all unique variable names from a template.

        Finds variables in {{var}}, {{var|fallback}}, and {% if var %} blocks.

        Args:
            template: The template string to scan.

        Returns:
            Sorted list of unique variable names found in the template.
        """
        if not template:
            return []

        var_names: set = set()

        # From {{var}} and {{var|fallback}} patterns
        for match in _VAR_PATTERN.finditer(template):
            var_names.add(match.group(1))

        # From {% if var %} patterns
        for match in _COND_PATTERN.finditer(template):
            var_names.add(match.group(1))

        # From {% if not var %} patterns
        for match in _NEG_COND_PATTERN.finditer(template):
            var_names.add(match.group(1))

        return sorted(var_names)

    def preview(
        self, template: str, sample_data: Optional[Dict[str, str]] = None
    ) -> str:
        """Preview a template using sample data.

        Args:
            template: The template string to preview.
            sample_data: Optional custom sample data. If not provided,
                         DEFAULT_SAMPLE_DATA is used.

        Returns:
            Rendered preview string.
        """
        data = sample_data if sample_data is not None else DEFAULT_SAMPLE_DATA
        return self.render(template, data)

    def validate_template(self, template: str) -> Dict:
        """Validate a template for common issues.

        Args:
            template: The template string to validate.

        Returns:
            Dict with keys: valid (bool), errors (list[str]), warnings (list[str]),
            variables (list[str]).
        """
        errors: List[str] = []
        warnings: List[str] = []

        if not template:
            errors.append("Template is empty")
            return {
                "valid": False,
                "errors": errors,
                "warnings": warnings,
                "variables": [],
            }

        # Check for unclosed variable tags
        open_count = template.count("{{")
        close_count = template.count("}}")
        if open_count != close_count:
            errors.append(
                f"Mismatched variable braces: {open_count} opening vs {close_count} closing"
            )

        # Check for unclosed conditional blocks
        if_count = len(re.findall(r"\{%\s*if\s+", template))
        endif_count = len(re.findall(r"\{%\s*endif\s*%\}", template))
        if if_count != endif_count:
            errors.append(
                f"Mismatched conditionals: {if_count} if blocks vs {endif_count} endif blocks"
            )

        # Check for unclosed spintax
        brace_depth = 0
        for ch in template:
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1
            if brace_depth < 0:
                errors.append("Extra closing brace found in spintax")
                break
        if brace_depth > 0:
            # Could be legitimate single braces, so just warn
            warnings.append(
                "Possible unclosed spintax brace (this may be a false positive)"
            )

        variables = self.extract_variables(template)
        if not variables:
            warnings.append("Template has no variable placeholders")

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "variables": variables,
        }
