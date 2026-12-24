<script lang="ts">
  // Stands in for AssistantHost: records what the page asks it.
  let asked = $state('');
  export async function ask(text = '') {
    asked = text;
  }
</script>

<pre data-testid="asked">{asked}</pre>
