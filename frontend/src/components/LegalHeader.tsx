import { Link, type Href } from "expo-router";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useAppTheme } from "@/hooks/useAppTheme";

export function LegalHeader() {
  const colors = useAppTheme();
  const styles = createStyles(colors);

  return (
    <View style={styles.header}>
      <Link href={"/" as Href} asChild>
        <Pressable
          accessibilityRole="link"
          accessibilityLabel="WePay, voltar ao início"
          style={({ pressed }) => [
            styles.brand,
            pressed && styles.pressed,
          ]}
        >
          <View style={styles.brandMark}>
            <Text style={styles.brandLetter}>W</Text>
          </View>
          <Text style={styles.brandName}>WePay</Text>
        </Pressable>
      </Link>
      <Text style={styles.headerLabel}>Documentos legais</Text>
    </View>
  );
}

const createStyles = (colors: ReturnType<typeof useAppTheme>) =>
  StyleSheet.create({
    header: {
      minHeight: 112,
      alignItems: "center",
      justifyContent: "center",
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: colors.borda,
      paddingHorizontal: 12,
      paddingTop: 22,
      paddingBottom: 20,
    },
    brand: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: 9,
      minHeight: 44,
      borderRadius: 6,
      paddingHorizontal: 5,
    },
    brandMark: {
      width: 34,
      height: 34,
      borderRadius: 10,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.principal,
    },
    brandLetter: {
      fontSize: 19,
      lineHeight: 23,
      fontWeight: "800",
      color: colors.textoSobrePrincipal,
    },
    brandName: {
      color: colors.texto,
      fontSize: 18,
      fontWeight: "800",
      letterSpacing: -0.5,
    },
    headerLabel: {
      color: colors.textoSecundarioSuave,
      fontSize: 13,
      lineHeight: 18,
      fontWeight: "600",
      marginTop: 4,
      textAlign: "center",
    },
    pressed: {
      opacity: 0.7,
    },
  });
